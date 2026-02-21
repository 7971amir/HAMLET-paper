from common import tasks, cores, task_count
from paper1.mapper import Mapper
from paper1.runtime import Runtime
from paper1.scheduler import Scheduler
from seeder import create_tasks
from src.plotter import Plotter
from src.reporter import Reporter
from src.task import CoreType

assert len(tasks) == task_count

mapper = Mapper(tasks=tasks, cores=cores)
core_tasks = mapper.run()

report_folder = f'./report/lambda-9/paper1-{len(cores)}cores-{task_count}tasks/'

reporter = Reporter(cores=cores, folder_name=report_folder)
reporter.report_tasks_reliability(tasks=tasks)

scheduler = Scheduler(core_tasks=core_tasks, cores=cores)
core_mappings = scheduler.schedule()

runtime = Runtime(tasks=tasks, cores=cores, core_mappings=core_mappings, error_in_seconds=1, core_tasks=core_tasks)

reporter.report_tasks_schedulability(core_mappings=core_mappings, file_name='design')
reporter.report_core_powers(core_mappings=core_mappings)

plotter = Plotter(core_mappings=core_mappings, cores=cores, report_folder=report_folder)
plotter.plot('design')
#
mapping, power_report, dropped_mapping, fault_mapping = runtime.manage()

reporter.report_tasks_schedulability(core_mappings=mapping, file_name='runtime')
reporter.report_tasks_schedulability(core_mappings=fault_mapping, file_name='fault')
reporter.report_tasks_schedulability(core_mappings=dropped_mapping, file_name='drop')
reporter.report_runtime_power(power_report=power_report)

plotter = Plotter(core_mappings=mapping, cores=cores, report_folder=report_folder)
plotter.plot('runtime')
