import enum
import math


class CoreType(enum.Enum):
    A15 = 'a15'
    A7 = 'a7'

    def get_voltage_frequency_pairs(self) -> list:
        max_frequency = int(self.get_max_frequency())
        min_frequency = int(self.get_min_frequency())
        voltages = self.get_voltages()
        result = []
        for i, frequency in enumerate(
                range(min_frequency, max_frequency + 1, (max_frequency - min_frequency) // (len(voltages) - 1))):
            result.append((frequency, voltages[i]))

        return result

    @staticmethod
    def get_time_in_voltage_frequency_pair(t: int, pair: tuple, base_pair: tuple) -> int:
        return int(t * base_pair[0] / pair[0])

    @staticmethod
    def get_voltages() -> list[float]:
        return [0.9, 0.95, 1, 1.05, 1.1]

    def get_pair_index(self, pair: tuple):
        if self == CoreType.A15:
            return self.get_voltage_frequency_pairs().index(pair)
        else:
            f = (pair[0] - 800000000) // 200000000 * 250000000 + 1000000000
            return CoreType.A15.get_voltage_frequency_pairs().index((f, pair[1]))

    def get_max_frequency(self) -> float:
        if self == CoreType.A15:
            return 2000 * 1e6
        else:
            return 1600 * 1e6

    def get_min_frequency(self) -> float:
        if self == CoreType.A15:
            return 1000 * 1e6
        else:
            return 800 * 1e6

    def get_static_power(self) -> float:
        if self == CoreType.A7:
            return 0.560952 + 0.00317606
        else:
            return 0.577963 + 0.00325009


class Runtime(object):
    def __init__(self, core_type: CoreType, time: float, power: float, power_trace: dict[tuple, list[float]]) -> None:
        self.core_type = core_type
        self.time = time
        self.power = power
        self.power_trace = power_trace


class Task(object):
    _d = 2
    _r_target = 0.99999
    _lambda_base = 1 / 1000

    def __init__(self, _id: int, name: str, period: int, runtimes: list[Runtime], primary: bool, dvsf_mapping: dict):
        self.id = _id
        self.name = name
        self.p = period
        self.t = dict(map(lambda x: (x.core_type, x.time), runtimes))
        self.power = dict(map(lambda x: (x.core_type, x.power), runtimes))
        self.trace = dict(map(lambda x: (x.core_type, x.power_trace), runtimes))
        self.replica_count = 0
        self.replica_ids = set()
        self.primary = primary
        self.master_task_id = None
        self.core_id = None
        self.r = None
        self.uuid = self.id
        self.schedule = True

        # paper1
        self.high_priority = True
        self.u = self.t[CoreType.A15] / self.p

        # rl dvfs
        self.dvfs_mapping = dvsf_mapping

    # @staticmethod
    # def calculate_reliability(f: float, core_type: CoreType, time: float) -> float:
    #     lambda_f = Task._lambda_base * math.pow(10,
    #                                             Task._d * (1 - f) / (1 - core_type.get_min_frequency())
    #                                             )
    #     return math.exp(-lambda_f * (time / 1000) / f)
    @staticmethod
    def calculate_reliability(f: float, core_type: CoreType, time: float) -> float:
        lambda_f = Task._lambda_base * math.pow(10, 0.2 / Task._d)
        return math.exp(-lambda_f * time / 1000)

    def _calculate_replica_count(self) -> int:
        r = Task.calculate_reliability(CoreType.A15.get_max_frequency(), CoreType.A15, self.t[CoreType.A15] / 1000)
        n = 0
        while r < Task._r_target:
            n += 1
            r = 1 - math.pow(1 - r, n)

        return n

    def __copy__(self) -> {}:
        return {
            'id': self.id,
            'name': self.name,
            'period': self.p,
            'w_a15': self.t[CoreType.A15],
            'w_a7': self.t[CoreType.A7],
            'p_a15': self.power[CoreType.A15],
            'p_a7': self.power[CoreType.A7],
            'primary': self.primary,
            'replica_count': self.replica_count,
            'replica_ids': self.replica_ids,
            'master_task_id': self.master_task_id,
            'core_id': self.core_id
        }

    def __repr__(self):
        type_task = 'R'
        if self.primary:
            type_task = ' P'
        return f"Task {self.id} - {self.name} - {type_task} on core {self.core_id}"

    def set_master_task_id(self, _id: int):
        self.master_task_id = _id
        if not self.primary:
            self.uuid = _id

    def set_core_id(self, _id: int):
        self.core_id = _id

    def set_reliability(self, r: float):
        self.r = r

    @property
    def r_target(self) -> float:
        return self._r_target


class Job(object):
    def __init__(self, job_id: int, task_id: int, task: Task, arrival_time: int, deadline: int, w_time: int,
                 primary: bool):
        self.id = job_id
        self.task_id = task_id
        self.task = task
        self.a = arrival_time
        self.d = deadline
        self.t = w_time
        self.primary = primary
        self.drop = False
        self.drop_at = None
        self.fault = False
        self.fault_at = False
        self.uuid = f"T{task_id} J{job_id}"

        self.high_priority = task.high_priority

    def __repr__(self):
        type_task = 'R'
        if self.primary:
            type_task = ' P'
        return f"{self.uuid} - {type_task}"
