import copy

from pymoo.algorithms.moo.nsga2 import NSGA2
from pymoo.operators.crossover.sbx import SBX
from pymoo.operators.mutation.pm import PolynomialMutation
from pymoo.operators.sampling.rnd import IntegerRandomSampling
from pymoo.optimize import minimize
from pymoo.termination import get_termination

from src.problem import TaskMappingProblem
from src.task import Task, CoreType, Runtime
from src.util import create_mapping_dto


class Mapper:
    def __init__(self, tasks: dict[int, Task], cores: list[CoreType]):
        self.tasks = tasks
        self.cores = cores

    def run(self):
        # Step 1: Extract primary tasks
        primary_tasks = copy.deepcopy(self.tasks)

        # Step 2: Create DTO for mapping primary tasks
        dto_primary = create_mapping_dto(primary_tasks)
        # print(dto_primary)

        # Initialize utilization and core task assignments
        empty_utilization = [0.0] * len(self.cores)  # initial_utilization
        core_tasks = [[] for _ in self.cores]
        core_tasks_empty = [[] for _ in self.cores]

        # Step 3: Map primary tasks
        best_solution, best_objectives = self._map(dto_primary, copy.deepcopy(empty_utilization), core_tasks_empty)

        utilization = [0.0] * len(self.cores)  # initial_utilization
        core_tasks = [[] for _ in self.cores]
        # Assign primary tasks to cores based on best_solution
        for i, task in enumerate(primary_tasks.values()):
            task = self.tasks[task.id]
            core_id = int(best_solution[0, i])
            if core_id == len(self.cores):
                core_id -= 1

            core_tasks[core_id].append(task)
            task.set_core_id(core_id)

            # Update utilization
            utilization[core_id] += task.t[self.cores[core_id]] / task.p

        # Step 4: Calculate reliability of primary tasks and identify those below target
        tasks_to_replicate = []
        for task in primary_tasks.values():
            task = self.tasks[task.id]
            # Find the core_id where the task is assigned
            core_id = next((idx for idx, tasks in enumerate(core_tasks) if task in tasks), None)
            if core_id is not None:
                core = self.cores[core_id]
                reliability = Task.calculate_reliability(core.get_min_frequency(), core,
                                                         task.t[self.cores[core_id]])
                if reliability < Task._r_target:
                    tasks_to_replicate.append(task)

        print(utilization)

        # Step 5: Iteratively add replicas until all tasks meet the target reliability
        while tasks_to_replicate:
            # Step 5a: Collect all replicas to be mapped in this iteration
            # new_replicas = dict()

            # Step 5b: For each task needing replicas, increase replica_count and create new replicas
            for task in tasks_to_replicate:
                # Increase replica_count
                task.replica_count += 1

                # Create a new replica task
                replica_task = Task(
                    _id=len(self.tasks),
                    name=f"{task.name}_replica_{task.replica_count}",
                    period=task.p,
                    runtimes=[
                        Runtime(CoreType.A15, task.t.get(CoreType.A15), task.power.get(CoreType.A15), task.trace.get(CoreType.A15)),
                        Runtime(CoreType.A7, task.t.get(CoreType.A7), task.power.get(CoreType.A7), task.trace.get(CoreType.A7))
                    ],
                    primary=False,
                )
                replica_task.set_master_task_id(task.id)
                task.replica_ids.add(replica_task.id)

                self.tasks[replica_task.id] = replica_task
                # new_replicas[replica_task.id] = replica_task

            # Step 5c: Create DTO for new replicas
            dto_replicas = create_mapping_dto(self.tasks)

            # Step 5d: Map the new replicas only
            best_solution_replicas, best_objectives_replicas = self._map(dto_replicas, copy.deepcopy(empty_utilization),
                                                                         core_tasks_empty)

            utilization = [0.0] * len(self.cores)  # initial_utilization
            core_tasks = [[] for _ in self.cores]
            # Step 5e: Assign the new replicas to cores based on best_solution_replicas
            for i, replica_dto in enumerate(dto_replicas):
                core_id = int(best_solution_replicas[0, i])
                core = self.cores[core_id]
                task = self.tasks[replica_dto['id']]
                task.set_core_id(core_id)
                core_tasks[core_id].append(task)

                # Update utilization
                utilization[core_id] += task.t[core] / task.p

            # print(create_mapping_dto(self.tasks))

            print(utilization)

            # Step 5f: Recalculate reliability for tasks with replicas
            tasks_to_replicate = []
            for task in primary_tasks.values():
                task = self.tasks[task.id]
                # Find all replicas of the task
                replicas = [replica for replica in self.tasks.values() if
                            not replica.primary and replica.master_task_id == task.id]

                core = self.cores[task.core_id]

                # Calculate combined reliability using the formula: 1 - (1-R1)*(1-R2)*...*(1-Rn)
                combined_reliability = 1.0 - task.calculate_reliability(core.get_min_frequency(), core, task.t[core])
                for replica in replicas:
                    # Find the core_id where the replica is assigned
                    replica_core_id = next((idx for idx, tasks in enumerate(core_tasks) if replica in tasks), None)
                    if replica_core_id is not None:
                        core = self.cores[replica_core_id]
                        replica_reliability = Task.calculate_reliability(core.get_min_frequency(), core, replica.t[
                            self.cores[replica_core_id]])
                        combined_reliability *= (1 - replica_reliability)

                combined_reliability = 1 - combined_reliability

                # Check if combined reliability meets the target
                if combined_reliability < Task._r_target:
                    tasks_to_replicate.append(task)
                else:
                    task.set_reliability(combined_reliability)

            # print(tasks_to_replicate)
        #
        # print(core_tasks)

        # Step 6: Final assignments and output
        # All tasks and replicas have been mapped to cores, and core_tasks contains the assignments

        # # Optionally, print or return core_tasks and utilization
        # for core_id, tasks in enumerate(core_tasks):
        #     core_label = self.cores[core_id].value.upper()  # 'A15' or 'A7'
        #     task_names = ", ".join([t.name for t in tasks]) if tasks else "---"
        #     print(f"P{core_id + 1} ({core_label}) Tasks: {task_names}")
        #
        # for core_id, util in enumerate(utilization):
        #     core_label = self.cores[core_id].value.upper()
        #     print(f"Utilization {core_label} (P{core_id + 1}): {util:.6f}")

        return core_tasks

    def _map(self, dto: list[dict], utilization: list[float], core_tasks: list[list[Task]]):
        # Pass core_tasks to the TaskMappingProblem
        problem = TaskMappingProblem(tasks=dto, cores=self.cores, initial_utilization=utilization,
                                     core_tasks=core_tasks)

        algorithm = NSGA2(
            pop_size=300,
            sampling=IntegerRandomSampling(),
            crossover=SBX(prob_var=0.9, eta=15),  # Lower eta for more diverse offspring
            mutation=PolynomialMutation(prob=0.9, eta=20),  # Higher mutation rate
            eliminate_duplicates=False
        )
        # [0.229125, 0.031625, 0.8849374999999999, 0.670125]
        # [0.0138125, 0.0, 0.009125, 0.0, 0.0, 0.8579374999999998, 0.87075, 0.0] eta = 10
        # [0.0, 0.0166875, 0.0, 0.0, 0.0, 0.8857499999999998, 0.8588125, 0.0] eta = 0
        #        [0.052199999999999996, 0.009125, 0.01825, 0.0, 0.9917791666666667, 0.9898791666666669]

        termination = get_termination("n_gen", 200)
        res = minimize(problem,
                       algorithm,
                       termination,
                       seed=4,
                       save_history=True,
                       verbose=False)

        # Extract and show the 10 best solutions
        best_solutions = res.X[:10]
        best_objectives = res.F[:10]
        return best_solutions, best_objectives
