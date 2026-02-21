from seeder import create_tasks
from src.task import CoreType

#
cores = [
    CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15,
    CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15,
    CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15,
    CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15,
    CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7,
    CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7,
    CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7,
    CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7,
]

task_count = 500
lambda_base = -7

# cores = [
#     CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15,
#     CoreType.A7, CoreType.A7,CoreType.A7, CoreType.A7,
# ]

# cores = [
#     CoreType.A15, CoreType.A15,
#     CoreType.A7, CoreType.A7,
# ]
# cores = [
#     CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15, CoreType.A15,
#     CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7, CoreType.A7,
#
# ]
tasks = dict(map(lambda t: (t.id, t), list(filter(lambda t: t.id < task_count, create_tasks().values()))))
