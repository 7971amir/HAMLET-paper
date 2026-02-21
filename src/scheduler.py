from operator import attrgetter
from typing import List

from src.task import Job, CoreType, Task
from src.util import calculate_hyper_period


class TimedJob(object):
    def __init__(self, timed_job_id: int, job: Job, start_time: int, end_time: int):
        self.id = timed_job_id
        self.job = job
        self.start_time = start_time
        self.end_time = end_time
        self.initial_start_time = start_time
        self.initial_end_time = end_time
        self.d = None
        self.drop = False
        self.drop_at = None
        self.fault = False
        self.fault_at = False
        self.runtime = []
        self.voltage_frequency_pair = None
        self.running_power = []
        self.range_power = ()

    def __repr__(self):
        return f"Job {self.job.uuid} - {self.job.primary} from {self.start_time} to {self.end_time}"


class Scheduler:
    def __init__(self, core_tasks: list[list[Task]], cores: list[CoreType]):
        self.core_tasks = core_tasks
        self.cores = cores

    def schedule(self) -> list[list[TimedJob]]:
        """
        Schedule each core independently.
        Use EDF for primary tasks and adjust replicas to minimize slack.
        """
        core_mappings = []
        timed_job_id = 0

        # sum(list(map(lambda x: x.t[self.cores[x.core_id]] / x.p, tasks)))
        hyper_period = max([calculate_hyper_period(tasks=tasks) for tasks in self.core_tasks])
        for core_id, tasks in enumerate(self.core_tasks):
            core_type = self.cores[core_id]
            print(f"\nScheduling tasks for core {core_id + 1} ({core_type.name})")

            # Create jobs for each task on this core
            jobs = self._generate_jobs(core_type, hyper_period, tasks)

            # Step 1: Schedule Replica Jobs to Minimize Slack (LDF)
            # replica_timed_jobs = []
            job_grouped_by_deadline = {}
            for job in jobs:
                if job.d in job_grouped_by_deadline.keys():
                    job_grouped_by_deadline[job.d].append(job)
                else:
                    job_grouped_by_deadline[job.d] = [job]

            timed_jobs = []  #
            job_execution_time = {}  # Dictionary to track remaining execution time of each job

            for deadline in sorted(job_grouped_by_deadline.keys()):
                timed_jobs = sorted(timed_jobs, key=lambda j: j.start_time)  # Sort final schedule by start time
                jobs_grouped_deadline = job_grouped_by_deadline[deadline]
                replica_jobs = list(filter(lambda j: not j.primary, jobs_grouped_deadline))
                primary_jobs = list(filter(lambda j: j.primary, jobs_grouped_deadline))
                # replica_jobs = sorted(replica_jobs, key=attrgetter('d'), reverse=True)  # LDF behavior

                # Step 2: Schedule Primary Jobs (EDF) with No Overlap with Replica Jobs
                candidate_jobs = []  # List of jobs that are candidates for scheduling (ready to run)
                running_job = None  # Currently running job
                t = 0  # Current time

                def check_replica_overlap(t: int, running_job):
                    """
                    Check if the current time `t` overlaps with any replica job.
                    Return True if overlap exists, otherwise False.
                    """
                    for r_job in reversed(timed_jobs):
                        if r_job.start_time < t <= r_job.end_time:
                            return True
                        # if r_job.start_time == t and running_job is not None:
                        #     return True

                    return False

                def check_primary_overlap(t: int):
                    """
                    Check if the current time `t` overlaps with any replica job.
                    Return True if overlap exists, otherwise False.
                    """
                    for r_job in timed_jobs:
                        if r_job.start_time <= t < r_job.end_time:
                            return True
                    return False

                # Step 3: Schedule jobs in EDF manner with preemption for primary jobs
                while t < deadline and primary_jobs:
                    # Add new jobs that arrive at this time to candidate jobs
                    new_jobs = list(filter(lambda job: job.a == t, primary_jobs))
                    candidate_jobs += new_jobs
                    candidate_jobs = sorted(candidate_jobs, key=attrgetter('a'),
                                            reverse=True)  # Sort by earliest deadline
                    candidate_jobs = sorted(candidate_jobs, key=attrgetter('d'))  # Sort by earliest deadline

                    # If there's no candidate job or current time overlaps with replica jobs, skip to the next time
                    if not candidate_jobs:
                        t += 1
                        continue
                    if check_primary_overlap(t):
                        if running_job:
                            timed_jobs[-1].end_time = t
                            timed_jobs[-1].runtime.append(f"[1] set endtime at {t}")
                            running_job = None

                        t += 1
                        continue

                    if running_job is None:
                        # If no job is running, pick the one with the earliest deadline
                        running_job = candidate_jobs[0]
                        timed_jobs.append(TimedJob(timed_job_id, running_job, t, t))  # Start new job timing
                        timed_jobs[-1].runtime.append(f"[2] define job at {t}")
                        timed_job_id += 1
                    else:
                        # Check if a new job with an earlier deadline has arrived, preempt if necessary
                        new_running_job = candidate_jobs[0]
                        if new_running_job.id != running_job.id or new_running_job.task_id != running_job.task_id:
                            timed_jobs[-1].end_time = t  # End the timing for the currently running job
                            timed_jobs[-1].runtime.append(f"[3] set end_at at {t}")
                            # key = f"T{running_job.task_id} - J{running_job.id}"
                            if job_execution_time[running_job.uuid] == running_job.t:
                                candidate_jobs.remove(running_job.uuid)

                            running_job = new_running_job
                            timed_jobs.append(TimedJob(timed_job_id, running_job, t, t))
                            timed_jobs[-1].runtime.append(f"[4] define job at {t}")
                            timed_job_id += 1

                    # Update execution time for the running job
                    # key = f"T{running_job.task_id} - J{running_job.id}"
                    if running_job.uuid in job_execution_time:
                        job_execution_time[running_job.uuid] += 1
                    else:
                        job_execution_time[running_job.uuid] = 1

                    t += 1  # Advance time

                    # Check if the running job has completed
                    if job_execution_time[running_job.uuid] == running_job.t:
                        timed_jobs[-1].end_time = t  # Mark the job's end time
                        timed_jobs[-1].runtime.append(f"[5] set end_at at {t}")
                        candidate_jobs.remove(running_job)  # Remove the job from the candidate list
                        running_job = None  # No job is running now

                t = deadline
                candidate_jobs = replica_jobs
                running_job = None

                replica_timed_jobs = []
                while t >= 0 and candidate_jobs:
                    candidate_jobs = sorted(candidate_jobs, key=attrgetter('a'), reverse=True)
                    if not candidate_jobs:
                        t -= 1
                        continue
                    # len(list(filter (lambda x: x.uuid == 'T30 J0', candidate_jobs))) > 0
                    if check_replica_overlap(t, running_job):
                        if running_job:
                            replica_timed_jobs[-1].start_time = t
                            replica_timed_jobs[-1].runtime.append(f"[6] set start at {t}")
                            running_job = None

                        t -= 1
                        continue

                    if running_job is None:
                        running_job = candidate_jobs[0]
                        replica_timed_jobs.append(TimedJob(timed_job_id, running_job, t, t))  # Start new job timing
                        replica_timed_jobs[-1].runtime.append(f"[7] define job at {t}")
                        timed_job_id += 1
                        if running_job.uuid not in job_execution_time.keys():
                            job_execution_time[running_job.uuid] = 1
                        else:
                            job_execution_time[running_job.uuid] += 1
                    else:
                        if running_job.uuid not in job_execution_time.keys():
                            job_execution_time[running_job.uuid] = 1
                        else:
                            job_execution_time[running_job.uuid] += 1

                        new_running_job = candidate_jobs[0]
                        if new_running_job.uuid != running_job.uuid:
                            replica_timed_jobs[-1].runtime.append(f"[8] set start at {t}")
                            replica_timed_jobs[-1].start_time = t  # End the timing for the currently running job
                            if job_execution_time[running_job.uuid] == running_job.t:
                                candidate_jobs.remove(running_job)

                            running_job = new_running_job
                            replica_timed_jobs.append(TimedJob(timed_job_id, running_job, t, t))
                            replica_timed_jobs[-1].runtime.append(f"[9] define job at {t}")
                            timed_job_id += 1

                    t -= 1  # Advance time
                    if job_execution_time[running_job.uuid] == running_job.t:
                        replica_timed_jobs[-1].start_time = t  # Mark the job's end time
                        replica_timed_jobs[-1].runtime.append(f"[10] set start at {t}")
                        candidate_jobs.remove(running_job)  # Remove the job from the candidate list

                        running_job = None  # No job is running now

                timed_jobs += replica_timed_jobs
                for job in timed_jobs:
                    job.d = job.end_time - job.start_time
                    job.voltage_frequency_pair = self.cores[core_id].get_voltage_frequency_pairs()[-1]
                    job.initial_end_time = job.end_time
                    job.initial_start_time = job.start_time
                    # if job.d == 0:
                    #     timed_jobs.remove(job)

            core_mappings.append(sorted(timed_jobs, key=lambda j: j.start_time))

        return core_mappings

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
