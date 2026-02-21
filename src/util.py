import math
from functools import reduce
from src.task import Task, Job


def _lcm(a, b):
    return abs(a * b) // math.gcd(a, b)


def calculate_hyper_period(tasks:  list[Task]) -> int:
    ps = [task.p for task in tasks]
    return reduce(_lcm, ps)


def create_mapping_dto(tasks:  dict[int, Task]):
    return list(map(lambda t: t.__copy__(), tasks.values()))
