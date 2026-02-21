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

    def run(self) -> list[list[Task]]:
        # Step 1: Extract primary tasks
        primary_tasks = copy.deepcopy(self.tasks)

        # Step 2: Create DTO for mapping primary tasks
        dto_primary = create_mapping_dto(primary_tasks)

        # Initialize utilization and core task assignments
        utilization = [0.0] * len(self.cores)  # initial_utilization
        core_tasks = [[] for _ in self.cores]

        # Step 3: Map primary tasks
        best_solution, best_objectives = self._map(dto_primary, copy.deepcopy(utilization), core_tasks)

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
                execution_time = core.get_time_in_voltage_frequency_pair(
                    task.t[core],
                    core.get_voltage_frequency_pairs()[0],
                    core.get_voltage_frequency_pairs()[-1],
                )
                reliability = Task.calculate_reliability(core.get_min_frequency(), core,
                                                         execution_time)
                if reliability < Task._r_target:
                    tasks_to_replicate.append(task)

        print(utilization)
        print(len(tasks_to_replicate))
        n = 1
        # Step 5: Iteratively add replicas until all tasks meet the target reliability
        while tasks_to_replicate:
            print(len(tasks_to_replicate))
            # Step 5a: Collect all replicas to be mapped in this iteration
            new_replicas = dict()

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
                        Runtime(CoreType.A15, task.t.get(CoreType.A15), task.power.get(CoreType.A15),
                                task.trace.get(CoreType.A15)),
                        Runtime(CoreType.A7, task.t.get(CoreType.A7), task.power.get(CoreType.A7),
                                task.trace.get(CoreType.A7))
                    ],
                    primary=False,
                    dvsf_mapping=task.dvfs_mapping
                )
                replica_task.set_master_task_id(task.id)
                task.replica_ids.add(replica_task.id)

                self.tasks[replica_task.id] = replica_task
                new_replicas[replica_task.id] = replica_task

            # Step 5c: Create DTO for new replicas
            dto_replicas = create_mapping_dto(new_replicas)

            # Step 5d: Map the new replicas only
            best_solution_replicas, best_objectives_replicas = self._map(dto_replicas, copy.deepcopy(utilization),
                                                                         core_tasks, n)
            n += 1
            #            [0.2719375, 0.07162500000000001, 0.88575, 0.22887500000000005]

            # Step 5e: Assign the new replicas to cores based on best_solution_replicas
            for i, replica_dto in enumerate(dto_replicas):
                core_id = int(best_solution_replicas[0, i])
                core = self.cores[core_id]
                replica_task = new_replicas[replica_dto['id']]
                replica_task.set_core_id(core_id)
                core_tasks[core_id].append(replica_task)

                # Update utilization
                utilization[core_id] += replica_task.t[core] / replica_task.p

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
                combined_reliability = 1.0
                execution_time = core.get_time_in_voltage_frequency_pair(
                    task.t[core],
                    core.get_voltage_frequency_pairs()[0],
                    core.get_voltage_frequency_pairs()[-1],
                )
                reliability = Task.calculate_reliability(core.get_min_frequency(), core,
                                                         execution_time)
                combined_reliability -= reliability
                for replica in replicas:
                    # Find the core_id where the replica is assigned
                    replica_core_id = next((idx for idx, tasks in enumerate(core_tasks) if replica in tasks), None)
                    if replica_core_id is not None:
                        replica_core = self.cores[replica_core_id]
                        execution_time = replica_core.get_time_in_voltage_frequency_pair(
                            replica.t[replica_core],
                            replica_core.get_voltage_frequency_pairs()[0],
                            replica_core.get_voltage_frequency_pairs()[-1],
                        )
                        replica_reliability = Task.calculate_reliability(replica_core.get_min_frequency(), replica_core,
                                                                         execution_time)
                        combined_reliability *= (1 - replica_reliability)

                combined_reliability = 1 - combined_reliability
                print(combined_reliability)

                # Check if combined reliability meets the target
                if combined_reliability < Task._r_target:
                    tasks_to_replicate.append(task)
                else:
                    task.set_reliability(combined_reliability)

            # print(tasks_to_replicate)
        #
        # print(core_tasks)

        # Step 6: Final assignments and output
        # # All tasks and replicas have been mapped to cores, and core_tasks contains the assignments
        #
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

    def _map(self, dto: list[dict], utilization: list[float], core_tasks: list[list[Task]], n = 0):
        # Pass core_tasks to the TaskMappingProblem
        problem = TaskMappingProblem(tasks=dto, cores=self.cores, initial_utilization=utilization,
                                     core_tasks=core_tasks, n = n)

        algorithm = NSGA2(
            pop_size=500,
            sampling=IntegerRandomSampling(),
            crossover=SBX(prob=0.5, eta=5),  # Lower eta for more diverse offspring
            mutation=PolynomialMutation(prob=0.5, eta=0),  # Higher mutation rate
            eliminate_duplicates=True
        )
        # [0.0, 0.0, 0.0, 0.0, 0.0, 0.37393750000000003, 0.5118125, 0.0]
        # [0.0138125, 0.0, 0.009125, 0.0, 0.0, 0.8579374999999998, 0.87075, 0.0] eta = 10
        # [0.0, 0.0166875, 0.0, 0.0, 0.0, 0.8857499999999998, 0.8588125, 0.0] eta = 0
        #        [0.052199999999999996, 0.009125, 0.01825, 0.0, 0.9917791666666667, 0.9898791666666669]

        termination = get_termination("n_gen", 400)
        res = minimize(problem,
                       algorithm,
                       termination,
                       seed=6,
                       save_history=False,
                       verbose=False)

        # Extract and show the 10 best solutions
        best_solutions = res.X[:1]
        best_objectives = res.F[:1]
        return best_solutions, best_objectives
