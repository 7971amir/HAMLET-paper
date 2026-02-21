from operator import attrgetter

from src.scheduler import TimedJob
from src.task import Job, CoreType, Task
from src.util import calculate_hyper_period


class Scheduler:
    def __init__(self, core_tasks: list[list[Task]], cores: list[CoreType]):
        self.core_tasks = core_tasks
        self.cores = cores

    def schedule(self) -> list[list[TimedJob]]:
        core_mappings = []
        timed_job_id = 0

        hyper_period = max([calculate_hyper_period(tasks=tasks) for tasks in self.core_tasks])
        for core_id, tasks in enumerate(self.core_tasks):
            core_type = self.cores[core_id]
            print(f"\nScheduling tasks for core {core_id + 1} ({core_type.name})")

            all_jobs = self._generate_jobs(core_type, hyper_period, tasks)

            job_grouped_by_deadline = {}
            for job in all_jobs:
                if job.d in job_grouped_by_deadline.keys():
                    job_grouped_by_deadline[job.d].append(job)
                else:
                    job_grouped_by_deadline[job.d] = [job]

            timed_jobs = []
            for deadline in sorted(job_grouped_by_deadline.keys()):
                jobs = job_grouped_by_deadline[deadline]
                timed_jobs = sorted(timed_jobs, key=lambda j: j.start_time)  # Sort final schedule by start time
                high_priority_jobs = list(filter(lambda job: job.high_priority, jobs))
                high_priority_jobs = sorted(high_priority_jobs, key=attrgetter('d'))

                t = 0
                candidate_jobs = []
                running_job = None
                job_execution_time = {}
                while t < deadline:
                    new_jobs = list(filter(lambda job: job.a == t, high_priority_jobs))
                    candidate_jobs += new_jobs

                    if not candidate_jobs:
                        t += 1
                        continue

                    if self.check_primary_overlap(t, timed_jobs=timed_jobs):
                        if running_job:
                            timed_jobs[-1].end_time = t
                            assert t <= timed_jobs[-1].job.d
                            timed_jobs[-1].runtime.append(f"[0] set endtime at {t}")
                            running_job = None

                        t += 1
                        continue

                    if running_job is None:
                        running_job = candidate_jobs[0]
                        timed_jobs.append(TimedJob(timed_job_id, running_job, t, t))  # Start new job timing
                        timed_jobs[-1].runtime.append(f"[1] define job at {t}")
                        timed_job_id += 1
                    else:
                        new_running_job = candidate_jobs[0]
                        if new_running_job.id != running_job.id or new_running_job.task_id != running_job.task_id:
                            timed_jobs[-1].end_time = t
                            assert t <= timed_jobs[-1].job.d
                            timed_jobs[-1].runtime.append(f"[2] set end_at at {t}")
                            if job_execution_time[running_job.uuid] == running_job.t:
                                candidate_jobs.remove(running_job.uuid)

                            running_job = new_running_job
                            timed_jobs.append(TimedJob(timed_job_id, running_job, t, t))
                            timed_jobs[-1].runtime.append(f"[3] define job at {t}")
                            timed_job_id += 1

                    if running_job.uuid in job_execution_time:
                        job_execution_time[running_job.uuid] += 1
                    else:
                        job_execution_time[running_job.uuid] = 1

                    t += 1  # Advance time

                    if job_execution_time[running_job.uuid] == running_job.t:
                        timed_jobs[-1].end_time = t  # Mark the job's end time
                        assert t <= timed_jobs[-1].job.d
                        timed_jobs[-1].runtime.append(f"[4] set end_at at {t}")

                        candidate_jobs.remove(running_job)  # Remove the job from the candidate list
                        running_job = None  # No job is running now

                low_priority_jobs = list(filter(lambda job: not job.high_priority, jobs))

                for timed_job in timed_jobs:
                    for job in low_priority_jobs:
                        if job.uuid == timed_job.job.uuid:
                            job.a = timed_job.end_time
                            assert job.a + job.t <= job.d

                low_priority_jobs = sorted(low_priority_jobs, key=attrgetter('d'))

                t = 0
                candidate_jobs = []
                running_job = None
                job_execution_time = {}
                while t < deadline:
                    new_jobs = list(filter(lambda job: job.a == t, low_priority_jobs))
                    candidate_jobs += new_jobs

                    if not candidate_jobs:
                        t += 1
                        continue

                    if self.check_primary_overlap(t, timed_jobs=timed_jobs):
                        if running_job:
                            timed_jobs[-1].end_time = t
                            assert t <= timed_jobs[-1].job.d
                            timed_jobs[-1].runtime.append(f"[5] set endtime at {t}")
                            running_job = None

                        t += 1
                        continue

                    if running_job is None:
                        running_job = candidate_jobs[0]
                        timed_jobs.append(TimedJob(timed_job_id, running_job, t, t))  # Start new job timing
                        timed_jobs[-1].runtime.append(f"[6] define job at {t}")
                        timed_job_id += 1
                    else:
                        new_running_job = candidate_jobs[0]
                        if new_running_job.id != running_job.id or new_running_job.task_id != running_job.task_id:
                            timed_jobs[-1].end_time = t
                            assert t <= timed_jobs[-1].job.d
                            timed_jobs[-1].runtime.append(f"[7] set end_at at {t}")
                            if job_execution_time[running_job.uuid] == running_job.t:
                                candidate_jobs.remove(running_job.uuid)

                            running_job = new_running_job
                            timed_jobs.append(TimedJob(timed_job_id, running_job, t, t))
                            timed_jobs[-1].runtime.append(f"[8] define job at {t}")
                            timed_job_id += 1

                    if running_job.uuid in job_execution_time:
                        job_execution_time[running_job.uuid] += 1
                    else:
                        job_execution_time[running_job.uuid] = 1

                    t += 1  # Advance time

                    if job_execution_time[running_job.uuid] == running_job.t:
                        timed_jobs[-1].end_time = t  # Mark the job's end time
                        assert t <= timed_jobs[-1].job.d
                        timed_jobs[-1].runtime.append(f"[9] set end_at at {t}")

                        candidate_jobs.remove(running_job)  # Remove the job from the candidate list
                        running_job = None  # No job is running now

                assert len(candidate_jobs) == 0

            for job in timed_jobs:
                job.d = job.end_time - job.start_time
                job.initial_end_time = job.end_time
                job.initial_start_time = job.start_time

                assert job.d > 0

            core_mappings.append(sorted(timed_jobs, key=lambda j: j.start_time))

        return core_mappings

    @staticmethod
    def check_primary_overlap(t: int, timed_jobs: list[TimedJob]) -> bool:
        for r_job in timed_jobs:
            if r_job.start_time <= t < r_job.end_time:
                return True
        return False

    @staticmethod
    def _generate_jobs(core_type: CoreType, hyper_period: int, tasks: list[Task]) -> list[Job]:
        jobs = []
        for task in tasks:
            period = task.p
            time_on_core = task.t[core_type]  # Task's execution time on this core
            job_arrival = 0  # Initial arrival time
            job_id = 0
            # Generate jobs for this task until the hyper-period is reached
            while job_arrival < hyper_period:
                # Calculate the deadline
                deadline = job_arrival + period

                # Create job for the current task
                job = Job(
                    job_id=job_id,
                    task_id=task.id,
                    task=task,
                    arrival_time=job_arrival,
                    deadline=deadline,  # Deadline is arrival time + task's period
                    w_time=time_on_core,  # Execution time depends on the core type
                    primary=task.primary
                )
                job_id += 1
                jobs.append(job)

                # Update arrival time for the next job in the next period
                job_arrival += period

        return jobs
