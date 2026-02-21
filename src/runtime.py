import copy
from operator import attrgetter
from random import *

from src.scheduler import TimedJob
from src.task import Task, CoreType, Job
from src.util import calculate_hyper_period
from src.manager import HAMLETOnlineManager


class Runtime(object):
    def __init__(self, tasks: dict[int, Task], cores: list[CoreType], core_mappings: list[list[TimedJob]],
                 error_in_seconds: int, core_tasks: list[list[Task]]):
        self.tasks = tasks
        self.cores = cores
        self.core_tasks = core_tasks
        self.runtime_core_mappings = core_mappings

        self.jobs_mapped_uuid = self._map_jobs()
        self.job_mapped_timed_jobs = self._map_timed_jobs_to_job()
        self.job_related_timed_jobs = self._map_jobs_to_related_timed_jobs()
        self.error_in_seconds = error_in_seconds
        self.max_hyper_period = max([calculate_hyper_period(tasks=tasks) for tasks in self.core_tasks])
        self.current_time = 0
        self.power_report = [[] for _ in self.cores]
        self.dropped = [[] for _ in self.cores]
        self.fault = [[] for _ in self.cores]
        self.deadlines = self._get_all_deadlines()
        self.i = 0

    def manage(self):
        errors_at = self._get_errors_at()
        dropped_jobs = []
        finished = {}
        print(f"total jobs {len(self.jobs_mapped_uuid)}.")

        ran_mapping = [[] for j in self.cores]
        for core_id, timed_jobs in enumerate(self.runtime_core_mappings):
            self._assert(timed_jobs, core_id)
            print(f"static dvfs on core {core_id}")
            self._run_dvfs(core_id, timed_jobs)
            self._assert(timed_jobs, core_id)

        while self.current_time < self.max_hyper_period:
            run_candidate = self._get_run_candidate()

            self._detect_fault_and_update_run_candidate(
                run_candidate=run_candidate,
                errors_at=errors_at
            )

            for core_id, core in enumerate(self.cores):
                static_power = core.get_static_power()
                timed_job_id = None
                if core_id in run_candidate.keys():
                    timed_job = run_candidate[core_id]
                    dynamic_power = timed_job.running_power[self.current_time - timed_job.start_time]
                    status = "Active"
                    power = dynamic_power + static_power
                    timed_job_id = timed_job.id
                else:
                    status = "Idle"
                    power = static_power

                self.power_report[core_id].append(
                    {
                        "Time": self.current_time,
                        "Power": power,
                        "Status": status,
                        "Timed Job Id": timed_job_id,
                    }
                )

            finished_jobs = set()
            for core_id, timed_job in run_candidate.items():
                job = timed_job.job
                if (timed_job.end_time == self.current_time + 1 and
                        timed_job.id == self.job_mapped_timed_jobs[job.uuid][-1].id):
                    finished_jobs.add(job.uuid)
                    finished[job.uuid] = {
                        "time": self.current_time,
                        'related': self.job_related_timed_jobs[job.uuid]
                    }
                    ran_mapping[core_id] += list(
                        filter(lambda j: not j.drop and not j.fault, self.job_mapped_timed_jobs[job.uuid]))

            if len(finished_jobs) > 0:
                dropped_jobs += self._drop_related_job_if_needed2(finished_timed_jobs=finished_jobs)

            self.current_time += 1
            if self.current_time % 100000 == 0:
                errors_at = self._get_errors_at()

        print(f"finished jobs {len(finished)}.")
        print(f"dropped jobs {len(dropped_jobs)}.")
        for i in self.power_report:
            print(max(
                [j['Power'] for j in i]
            ))

            print(sum(
                [j['Power'] for j in i]
            ) / len(i))

            print("\n")

        # for core_id, mapping in enumerate(ran_mapping):
        #     print(f"final assert on core {core_id}")
        #     self._assert(sorted(mapping, key=attrgetter('start_time')), core_id)

        return ran_mapping, self.power_report, self.dropped, self.fault

    def _get_run_candidate(self) -> dict[int, TimedJob]:
        run_candidate = {}
        for core_id, core in enumerate(self.cores):
            for job_index, timed_job in enumerate(self.runtime_core_mappings[core_id]):
                if timed_job.start_time <= self.current_time < timed_job.end_time and not timed_job.fault and not timed_job.drop:
                    run_candidate[core_id] = timed_job
                    break

        return run_candidate

    def _detect_fault_and_update_run_candidate(self,
                                               run_candidate: dict[int, TimedJob],
                                               errors_at: dict[int, int]
                                               ):

        if self.current_time in errors_at.keys():
            core_id = errors_at[self.current_time]
            if core_id not in run_candidate.keys():
                return

            substitute_timed_job = self._shift_back_and_return_a_timedJob(
                core_id=core_id,
                faulty_timed_job=run_candidate[core_id])
            if substitute_timed_job is not None:
                run_candidate[core_id] = substitute_timed_job
            else:
                run_candidate.pop(core_id)

    def _get_errors_at(self):
        errors_at = {}
        while len(errors_at) < self.error_in_seconds:
            errors_at[randint(0, 9999999) + self.current_time] = randint(0, len(self.cores) - 1)

        return errors_at

    def _shift_back_and_return_a_timedJob(self,
                                          core_id: int,
                                          faulty_timed_job: TimedJob
                                          ) -> TimedJob | None:
        print("\nfault detected ", faulty_timed_job.id, self.current_time, core_id)
        dropped_timed_job_ids = set()
        faulty_timed_jobs = self.job_mapped_timed_jobs[faulty_timed_job.job.uuid]
        for timed_job in faulty_timed_jobs:
            if timed_job.end_time > self.current_time:
                dropped_timed_job_ids.add(timed_job.id)
                timed_job.fault = True
                timed_job.fault_at = self.current_time
                job = timed_job.job
                job.fault = True
                job.fault_at = self.current_time

        for timed_job in self.runtime_core_mappings[core_id]:
            if timed_job.id in dropped_timed_job_ids:
                print(f"Dropping timed {timed_job.id}")
                self.fault[core_id].append(timed_job)
                self.runtime_core_mappings[core_id].remove(timed_job)

        self._assert(self.runtime_core_mappings[core_id], core_id)
        self._re_arrange_timed_jobs(self.runtime_core_mappings[core_id], core_id)
        self._assert(self.runtime_core_mappings[core_id], core_id)

        self._run_dvfs(core_id=core_id, timed_jobs=self.runtime_core_mappings[core_id])
        self._assert(self.runtime_core_mappings[core_id], core_id)

        for timed_job in self.runtime_core_mappings[core_id]:
            if timed_job.start_time == self.current_time:
                return timed_job

        return None

    def _drop_related_job_if_needed2(self, finished_timed_jobs: set) -> list:
        n = 0
        dropped_timed_job_ids = set()
        dropped_job_uuid = set()
        for core_id, timed_jobs in enumerate(self.runtime_core_mappings):
            self._assert(timed_jobs, core_id)

        for job_uuid in finished_timed_jobs:
            for related_uuid, timed_jobs in self.job_related_timed_jobs[job_uuid].items():
                for timed_job in timed_jobs:
                    if self.current_time < timed_job.end_time:
                        dropped_timed_job_ids.add(timed_job.id)
                        dropped_job_uuid.add(timed_job.job.uuid)
                        n += 1

                        timed_job.drop = True
                        timed_job.drop_at = self.current_time
                        timed_job.job.drop = True
                        timed_job.job.drop_at = self.current_time

        for core_id, timed_jobs in enumerate(self.runtime_core_mappings):
            self._assert(timed_jobs, core_id)

            re_arrange = False
            for timed_job in timed_jobs:
                if timed_job.id in dropped_timed_job_ids:
                    timed_jobs.remove(timed_job)
                    self.dropped[core_id].append(timed_job)
                    re_arrange = True

            if re_arrange:
                self._re_arrange_timed_jobs(timed_jobs=timed_jobs, core_id=core_id)

                self._assert(timed_jobs, core_id)

                self._run_dvfs(core_id=core_id, timed_jobs=timed_jobs)

                self._assert(timed_jobs, core_id)

        return list(dropped_job_uuid)

    def _map_timed_jobs_to_job(self) -> dict[str, list[TimedJob]]:
        mapped_jobs = {}
        for core_id, timed_jobs in enumerate(self.runtime_core_mappings):
            for timed_job in timed_jobs:
                if timed_job.job.uuid not in mapped_jobs.keys():
                    mapped_jobs[timed_job.job.uuid] = [timed_job]
                else:
                    mapped_jobs[timed_job.job.uuid].append(timed_job)

        for uuid, timed_jobs in mapped_jobs.items():
            job = timed_jobs[0].job
            task = job.task
            core = self.cores[task.core_id]
            high_frequency_pair = core.get_voltage_frequency_pairs()[-1]
            t = 0
            for timed_job in timed_jobs:
                timed_job.running_power = task.trace[core][high_frequency_pair][t:t + timed_job.d]
                timed_job.range_power = (t, t + timed_job.d)
                t += timed_job.d

        return mapped_jobs

    def _map_jobs(self) -> dict[str, Job]:
        mapped = {}
        for core_id, timed_jobs in enumerate(self.runtime_core_mappings):
            for timed_job in timed_jobs:
                mapped[timed_job.job.uuid] = timed_job.job

        return mapped

    def _re_arrange_timed_jobs(self, timed_jobs: list[TimedJob], core_id: int):
        self.i += 1
        # print("i: {} \n\n".format(self.i))
        deadlines = self._get_sorted_deadlines(core_id)

        previous_deadline = 0
        previous_end = 0
        for deadline in deadlines:
            timed_jobs_before_deadline = list(filter(
                lambda j: max(self.current_time, previous_deadline) < j.end_time <= deadline, timed_jobs))

            if len(timed_jobs_before_deadline) == 0:
                previous_deadline = deadline
                previous_end = deadline
                continue

            index_of_first_replica = len(timed_jobs_before_deadline)
            for index, timed_job in enumerate(timed_jobs_before_deadline):
                if not timed_job.job.primary:
                    index_of_first_replica = index
                    break

            primary_timed_jobs = timed_jobs_before_deadline[0:index_of_first_replica]
            replica_timed_jobs = timed_jobs_before_deadline[index_of_first_replica:]
            assert len(list(filter(lambda j: not j.job.primary, primary_timed_jobs))) == 0
            assert len(list(filter(lambda j: j.job.primary, replica_timed_jobs))) == 0

            if primary_timed_jobs:
                first_primary = primary_timed_jobs[0]
                first_primary.start_time = min(max(self.current_time, previous_deadline), first_primary.start_time)
                # first_primary.start_time = max(
                #     min(self.current_time, first_primary.start_time),
                #     previous_end,
                #     first_primary.job.a)
                first_primary.runtime.append(f"[18] set start to {first_primary.start_time}")

                first_primary.end_time = first_primary.start_time + first_primary.d
                first_primary.runtime.append(f"[19] set end to {first_primary.end_time}")

                previous_end = first_primary.end_time
                for primary_job in primary_timed_jobs[1:]:
                    assert min(primary_job.start_time, previous_end) == previous_end

                    primary_job.start_time = min(primary_job.start_time, previous_end)
                    primary_job.runtime.append(f"[20] set start to {primary_job.start_time}")

                    primary_job.end_time = primary_job.start_time + primary_job.d
                    primary_job.runtime.append(f"[21] set end to {primary_job.end_time}")

                    previous_end = primary_job.end_time

            if replica_timed_jobs:
                first_replica = replica_timed_jobs[0]
                index = 0
                # if first_replica.start_time <= self.current_time < first_replica.end_time:
                #     index = 1

                previous_start = deadline
                for replica_job in reversed(replica_timed_jobs[index:]):
                    replica_job.start_time = previous_start - replica_job.d
                    replica_job.runtime.append(f"[22] set start to {replica_job.start_time}")

                    replica_job.end_time = replica_job.start_time + replica_job.d
                    replica_job.runtime.append(f"[23] set end to {replica_job.end_time}")

                    previous_start = replica_job.start_time

                previous_end = replica_timed_jobs[-1].end_time

            primary_timed_jobs = timed_jobs_before_deadline[0:index_of_first_replica]
            replica_timed_jobs = timed_jobs_before_deadline[index_of_first_replica:]
            assert len(list(filter(lambda j: not j.job.primary, primary_timed_jobs))) == 0
            assert len(list(filter(lambda j: j.job.primary, replica_timed_jobs))) == 0

            previous_deadline = deadline

        self._assert(timed_jobs, core_id=core_id)

    def _get_sorted_deadlines(self, core_id: int) -> list[int]:
        return self.deadlines[core_id]

    def _assert(self, timed_jobs: list[TimedJob], core_id: int):
        deadlines = self._get_sorted_deadlines(core_id)
        previous_deadline = 0
        for deadline in deadlines:
            timed_jobs_before_deadline = list(filter(
                lambda j: previous_deadline < j.end_time <= deadline, timed_jobs))

            if len(timed_jobs_before_deadline) == 0:
                previous_deadline = deadline
                continue

            for timed_job in reversed(timed_jobs_before_deadline):
                if not timed_job.job.primary and self.current_time <= timed_job.end_time:
                    assert timed_job.end_time == deadline
                    break

            previous_deadline = deadline

        if len(timed_jobs) > 0:
            previous_job = timed_jobs[0]
            for timed_job in timed_jobs[1:]:
                assert timed_job.start_time >= previous_job.end_time
                assert timed_job.end_time > timed_job.start_time

                previous_job = timed_job

    def _map_jobs_to_related_timed_jobs(self) -> dict[str, dict[str, list[TimedJob]]]:
        mapped = {}
        r = 0
        for uuid, job in self.jobs_mapped_uuid.items():
            for uuid2, job2 in self.jobs_mapped_uuid.items():
                if uuid == uuid2:
                    continue

                if job.task_id != job2.task_id and job.task.uuid == job2.task.uuid and job.id == job2.id:
                    if job.uuid not in mapped.keys():
                        mapped[job.uuid] = {
                            job2.uuid: self.job_mapped_timed_jobs[job2.uuid]
                        }
                    else:
                        mapped[job.uuid][job2.uuid] = self.job_mapped_timed_jobs[job2.uuid]

        print(f"Mapped {r} timed")

        return mapped

    def _run_dvfs(self, core_id: int, timed_jobs: list[TimedJob]):
        core = self.cores[core_id]
        deadlines = self._get_sorted_deadlines(core_id)

        previous_deadline = 0
        for deadline in deadlines:
            timed_jobs_before_deadline = list(filter(
                lambda j: max(self.current_time, previous_deadline) < j.end_time <= deadline, timed_jobs))

            if len(timed_jobs_before_deadline) == 0:
                previous_deadline = deadline
                continue

            index_of_first_replica = len(timed_jobs_before_deadline)
            for index, timed_job in enumerate(timed_jobs_before_deadline):
                if not timed_job.job.primary:
                    index_of_first_replica = index
                    break

            primary_timed_jobs = timed_jobs_before_deadline[0:index_of_first_replica]
            replica_timed_jobs = timed_jobs_before_deadline[index_of_first_replica:]
            assert len(list(filter(lambda j: not j.job.primary, primary_timed_jobs))) == 0
            assert len(list(filter(lambda j: j.job.primary, replica_timed_jobs))) == 0

            if primary_timed_jobs:
                first_replica_timed_job = None
                if replica_timed_jobs:
                    first_replica_timed_job = replica_timed_jobs[0]

                last_primary_timed_job_index = timed_jobs.index(primary_timed_jobs[-1])
                if last_primary_timed_job_index == len(timed_jobs) - 1 or (
                        timed_jobs[last_primary_timed_job_index + 1].start_time > deadline and
                        len(replica_timed_jobs) == 0):
                    self._run_dvfs_for_primaries(
                        primary_timed_jobs=primary_timed_jobs,
                        first_replica_timed_job=first_replica_timed_job,
                        deadline=deadline,
                        previous_deadline=previous_deadline,
                        core=core)

            if replica_timed_jobs:
                last_primary_timed_job = None
                if primary_timed_jobs:
                    last_primary_timed_job = primary_timed_jobs[-1]

                self._run_dvfs_for_replicas(
                    replica_timed_jobs=replica_timed_jobs,
                    last_primary_timed_job=last_primary_timed_job,
                    deadline=deadline,
                    previous_deadline=previous_deadline,
                    core=core)

            primary_timed_jobs = timed_jobs_before_deadline[0:index_of_first_replica]
            replica_timed_jobs = timed_jobs_before_deadline[index_of_first_replica:]
            assert len(list(filter(lambda j: not j.job.primary, primary_timed_jobs))) == 0
            assert len(list(filter(lambda j: j.job.primary, replica_timed_jobs))) == 0

            previous_deadline = deadline

    def _run_dvfs_for_primaries(self,
                                primary_timed_jobs: list[TimedJob],
                                first_replica_timed_job: None | TimedJob,
                                deadline: int,
                                previous_deadline: int,
                                core: CoreType
                                ):
        total_slack_time = 0
        previous_end_time = max(self.current_time, previous_deadline, primary_timed_jobs[0].start_time)
        # print(previous_end_time, primary_timed_jobs, first_replica_timed_job, deadline)
        for timed_job in primary_timed_jobs:
            total_slack_time += max(timed_job.start_time - previous_end_time, 0)
            previous_end_time = timed_job.end_time

        if first_replica_timed_job:
            total_slack_time += first_replica_timed_job.start_time - previous_end_time
        else:
            total_slack_time += max(deadline - previous_end_time, 0)

        # print(total_slack_time)

        timed_jobs_mapped_slack_slot = Runtime._get_timed_jobs_slack_time(
            primary_timed_jobs,
            total_slack_time,
            core
        )
        shift_value_in_time = 0
        for timed_job in primary_timed_jobs:
            # assert timed_job.start_time >= previous_deadline
            # assert timed_job.end_time <= deadline
            if first_replica_timed_job:
                assert timed_job.end_time <= first_replica_timed_job.start_time

            timed_job.start_time = timed_job.start_time + shift_value_in_time
            timed_job.runtime.append(f"[11] set start to {timed_job.start_time} at {self.current_time}")

            timed_job.end_time = timed_job.start_time + timed_job.d + timed_jobs_mapped_slack_slot[timed_job.id]
            timed_job.runtime.append(f"[12] set end to {timed_job.end_time} at {self.current_time}")

            # # assert timed_job.end_time <= deadline
            # if first_replica_timed_job:
            #     assert timed_job.end_time <= first_replica_timed_job.start_time

            timed_job.d = timed_job.end_time - timed_job.start_time

            assert timed_job.d <= (timed_job.initial_end_time - timed_job.initial_start_time) * 2

            shift_value_in_time += timed_jobs_mapped_slack_slot[timed_job.id]

    def _run_dvfs_for_replicas(self,
                               replica_timed_jobs: list[TimedJob],
                               last_primary_timed_job: None | TimedJob,
                               deadline: int,
                               previous_deadline: int,
                               core: CoreType
                               ):
        if replica_timed_jobs[-1].end_time != deadline:
            print("Replica timed fucked")
            exit(-1)

        total_slack_time = 0
        previous_start_time = replica_timed_jobs[-1].start_time
        for timed_job in list(reversed(replica_timed_jobs))[1:]:
            if previous_start_time < self.current_time:
                return  # todo: replica task is running

            total_slack_time += previous_start_time - timed_job.end_time
            previous_start_time = timed_job.start_time

        if last_primary_timed_job:
            total_slack_time += previous_start_time - last_primary_timed_job.end_time
        else:
            total_slack_time += previous_start_time - max(previous_deadline, self.current_time)

        timed_jobs_mapped_slack_slot = Runtime._get_timed_jobs_slack_time(
            timed_jobs=replica_timed_jobs,
            total_slack_time=total_slack_time,
            core=core
        )

        shift_value_in_time = 0
        for timed_job in reversed(replica_timed_jobs):
            timed_job.end_time = timed_job.end_time - shift_value_in_time
            timed_job.runtime.append(f"[13] set end to {timed_job.end_time} at {self.current_time}")

            timed_job.start_time = timed_job.end_time - timed_job.d - timed_jobs_mapped_slack_slot[timed_job.id]
            timed_job.runtime.append(f"[14] set start to {timed_job.start_time} at {self.current_time}")

            if last_primary_timed_job:
                assert last_primary_timed_job.end_time <= timed_job.start_time

            timed_job.d = timed_job.end_time - timed_job.start_time
            shift_value_in_time += timed_jobs_mapped_slack_slot[timed_job.id]

    @staticmethod
    def _get_timed_jobs_slack_time(
            timed_jobs: list[TimedJob],
            total_slack_time: int,
            core: CoreType
    ) -> dict[int, int]:
        voltage_frequency_pairs = core.get_voltage_frequency_pairs()
        timed_jobs_mapped_slack_slot = {}

        timed_jobs_mapped_duration = {}
        for timed_job in timed_jobs:
            if timed_job.voltage_frequency_pair == voltage_frequency_pairs[0]:
                timed_jobs_mapped_slack_slot[timed_job.id] = 0
                continue

            timed_jobs_mapped_duration[timed_job.id] = timed_job.d

        total_duration = sum(timed_jobs_mapped_duration.values())
        for timed_job in timed_jobs:
            if timed_job.voltage_frequency_pair == voltage_frequency_pairs[0]:
                continue

            slack_slot = int(timed_jobs_mapped_duration[timed_job.id] / total_duration * total_slack_time)
            for pair in voltage_frequency_pairs:
                current_slack_time = core.get_time_in_voltage_frequency_pair(
                    t=timed_job.d,
                    pair=pair,
                    base_pair=timed_job.voltage_frequency_pair
                ) - timed_job.d

                if 0 < current_slack_time <= slack_slot:
                    timed_jobs_mapped_slack_slot[timed_job.id] = current_slack_time
                    Runtime._update_running_power(timed_job, pair, core)
                    timed_job.voltage_frequency_pair = pair
                    break
            else:
                timed_jobs_mapped_slack_slot[timed_job.id] = 0
        return timed_jobs_mapped_slack_slot

    @staticmethod
    def _update_running_power(timed_job: TimedJob, pair: tuple, core: CoreType):
        mapped_start = core.get_time_in_voltage_frequency_pair(timed_job.range_power[0], pair,
                                                               timed_job.voltage_frequency_pair)
        mapped_end = core.get_time_in_voltage_frequency_pair(timed_job.range_power[1], pair,
                                                             timed_job.voltage_frequency_pair)

        timed_job.running_power = timed_job.job.task.trace[core][pair][mapped_start:mapped_end]
        timed_job.range_power = (mapped_start, mapped_end)
        assert len(timed_job.running_power) > 0

    def _get_all_deadlines(self):
        res = []
        for core_id, timed_jobs in enumerate(self.runtime_core_mappings):
            deadlines = set()
            for timed_job in timed_jobs:
                job = timed_job.job
                deadlines.add(job.d)
            deadlines = list(deadlines)
            deadlines.sort()
            res.append(deadlines)

        return res
