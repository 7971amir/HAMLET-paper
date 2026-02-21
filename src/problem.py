from src.task import CoreType, Task

# Example Task Set (Wi: Worst-case execution time for a15 and a7, Pi: Period, n: replicas)
# tasks = [
#     {"w_a15": 1, "w_a7": 2, "period": 12, "replica_count": 2},
#     {"w_a15": 2, "w_a7": 4, "period": 18, "replica_count": 1},
#     {"w_a15": 3, "w_a7": 6, "period": 12, "replica_count": 2},
#     {"w_a15": 4, "w_a7": 8, "period": 18, "replica_count": 1}
# ]
#
# # Core types and count
# core_types = ["a15", "a15", "a7", "a7"]  # Cortex-A15 and Cortex-A7
# core_count = len(core_types)

import numpy as np
from pymoo.core.problem import Problem
from src.task import CoreType


class TaskMappingProblem(Problem):
    def __init__(self, tasks: list[dict], cores: list[CoreType], initial_utilization: list[float],
                 core_tasks: list[list[Task]], n=0):
        # self.tasks = dict(map(lambda t: (t['id'], t), tasks))
        self.tasks = tasks
        self.cores = cores
        self.utilization = initial_utilization
        self.core_tasks = core_tasks  # Dictionary of core_id -> list of assigned task_ids (primary and replicas)

        n_var = len(self.tasks)  # 1 primary + n replicas for each task
        n_obj = 3  # Three objectives: (1) minimize A15 assignment, (2) minimize max utilization, (3) minimize diff
        n_constr = len(cores)  # Constraints: each core's utilization < 1
        super().__init__(n_var=n_var, n_obj=n_obj, n_constr=n_constr, xl=0, xu=len(cores))
        self.n = n

    def _evaluate(self, X, out, *args, **kwargs):
        pop_size = X.shape[0]
        utilization = np.tile(self.utilization, (pop_size, 1))  # Initialize utilization with initial values
        power_objective = np.zeros(pop_size)
        power_objective_a7 = np.zeros(pop_size)
        replica_a7 = np.zeros(pop_size)
        master_a7 = np.zeros(pop_size)

        for i in range(pop_size):
            task_start_idx = 0  # Reset for each solution (individual)

            primary_cores = {}
            for _id, task in enumerate(self.tasks):
                primary_cores[task['id']] = int(X[i, _id])
                if primary_cores[task['id']] == len(self.cores):
                    primary_cores[task['id']] -= 1
                    # X[i, _id] = primary_cores[task['id']]

            for task in self.tasks:
                current_core = int(primary_cores[task['id']])
                # for t_id in primary_cores.keys():
                #     if (
                #             t_id != task['id'] and
                #             primary_cores[t_id] == current_core and
                #             (
                #                     (
                #                             task['primary'] and
                #                             not self.tasks[t_id]['primary'] and
                #                             task['id'] == self.tasks[t_id]['master_task_id']
                #                     )
                #                     or
                #                     (
                #                             not task['primary'] and
                #                             not self.tasks[t_id]['primary'] and
                #                             task['master_task_id'] == self.tasks[t_id]['master_task_id']
                #                     )
                #             )
                #     ):
                #         # print(i)
                #         # print(current_core)
                #         # print(utilization[i, current_core])
                #         # print(f"current_core value: {current_core}, type: {type(current_core)}", flush=True)
                #         utilization[i, current_core] = np.inf
                #
                #         # if isinstance(current_core, int) and current_core >= 0 and current_core < len(self.cores):
                #         #     print(f"current_core is valid: {current_core}")
                #         # else:
                #         #     print(f"current_core is invalid or out of bounds: {current_core}")
                #         # utilization[i, current_core] = np.inf  # Penalize for invalid assignments
                if len(self.cores) != 4 or self.n > 3:
                    for t in self.core_tasks[current_core]:
                        if (t.primary and t.id == task['master_task_id']) or (
                                not t.primary and t.master_task_id == task['master_task_id']):
                            utilization[i, current_core] = np.inf  # Penalize for invalid assignments

                # Penalize for assigning primary tasks to high-power cores (A15)

                if self.cores[current_core] == CoreType.A15:
                    power_objective[i] += task["p_a15"]
                else:
                    if not task['primary']:
                        replica_a7[i] += 1
                    else:
                        master_a7[i] -= 1

                    power_objective_a7[i] -= task['p_a7']

                # Update utilization for primary core
                if self.cores[current_core] == CoreType.A15:
                    utilization[i, current_core] += task["w_a15"] / task["period"]
                else:
                    utilization[i, current_core] += task["w_a7"] / task["period"]

                # # Check for core overload and apply penalty if utilization exceeds 1
                # if utilization[i, current_core] > 1:
                #     utilization[i, current_core] = np.inf  # Penalize over-utilized cores

                task_start_idx += 1  # Move to the next task

        # Objective 2: Minimize max utilization
        # f2 = np.max(utilization, axis=1)
        # f2 = np.count_nonzero(utilization, axis=1)
        # Objective 3: Minimize the difference between max and min utilization
        # f3 = np.max(utilization, axis=1) - np.min(utilization, axis=1)
        #
        # Constraints: utilization of each core < 1
        g = utilization - 1.0

        # Ensure the shape of the constraints matches the number of cores
        out["F"] = np.column_stack([master_a7, replica_a7, power_objective])  # Three objectives
        out["G"] = g  # Ensure G has the correct shape: (pop_size, number_of_cores)
