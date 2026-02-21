from operator import attrgetter
from src.task import Task, CoreType
import copy


class Mapper:
    def __init__(self, tasks: dict[int, Task], cores: list[CoreType]):
        self.tasks = tasks
        self.cores = cores

    def run(self) -> list[list[Task]]:
        task_size = len(self.tasks)
        self._generate_replicas()

        primary_tasks = list(self.tasks.values())[:task_size]
        replica_tasks = list(self.tasks.values())[task_size:]
        utilization = [0.0] * len(self.cores)
        core_tasks = [[] for _ in self.cores]

        primary_tasks = sorted(primary_tasks, key=attrgetter('u'))
        for task in primary_tasks:
            core_id = utilization.index(min(utilization))
            utilization[core_id] += task.t[self.cores[core_id]] / task.p
            core_tasks[core_id].append(task)
            task.core_id = core_id
            core = self.cores[core_id]
            execution_time = core.get_time_in_voltage_frequency_pair(
                task.t[core],
                core.get_voltage_frequency_pairs()[0],
                core.get_voltage_frequency_pairs()[-1],
            )
            reliability = Task.calculate_reliability(core.get_min_frequency(), core,
                                                     execution_time)
            task.set_reliability(reliability)

        for replica_task in replica_tasks:
            sorted_indices = sorted(range(len(utilization)), key=lambda i: utilization[i])
            for core_id in sorted_indices:
                master_task = self.tasks[replica_task.master_task_id]
                if core_id != master_task.core_id:
                    utilization_of_replica = replica_task.t[self.cores[core_id]] / replica_task.p
                    if utilization[core_id] + utilization_of_replica > 1:
                        replica_task.schedule = False
                        continue
                    utilization[core_id] += utilization_of_replica
                    core_tasks[core_id].append(replica_task)
                    replica_task.core_id = core_id

                    core = self.cores[core_id]
                    execution_time = core.get_time_in_voltage_frequency_pair(
                        replica_task.t[core],
                        core.get_voltage_frequency_pairs()[0],
                        core.get_voltage_frequency_pairs()[-1],
                    )
                    reliability = Task.calculate_reliability(core.get_min_frequency(), core,
                                                             execution_time)
                    master_task.set_reliability(1 - (1 - master_task.r) * (1 - reliability))
                    break
            else:
                replica_task.schedule = False
                print(f"no core found for replica {replica_task}")

        print(utilization)
        return core_tasks

    def _generate_replicas(self):
        new_task_id = len(self.tasks)
        new_tasks = {}
        for task_id, task in self.tasks.items():
            replica = copy.deepcopy(task)
            replica.id = new_task_id
            replica.master_task_id = task_id
            replica.name += f"_replica"
            replica.primary = False
            replica.high_priority = False

            task.replica_ids.add(new_task_id)
            task.replica_count = 1

            new_tasks[new_task_id] = replica
            new_task_id += 1

        for task_id, task in new_tasks.items():
            self.tasks[task_id] = task
