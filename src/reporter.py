import os
from operator import attrgetter

import pandas as pd

from src.scheduler import TimedJob
from src.task import CoreType, Task


class Reporter:
    def __init__(self, cores: list[CoreType], folder_name: str):
        self.cores = cores
        self.folder_name = folder_name
        os.makedirs(folder_name, exist_ok=True)

    def report_tasks_reliability(self, tasks: dict[int, Task]):
        """
        Create an CSV report with all fields of tasks and their reliability.
        The file is saved in ./report/reliability.xlsx.
        """
        # Prepare data for DataFrame
        data = []
        for task in tasks.values():
            if task.schedule:
                core_name = self.cores[task.core_id].value
                execution_time = task.t[self.cores[task.core_id]]
                power_usage = task.power[self.cores[task.core_id]]
            else:
                core_name = ''
                execution_time = ''
                power_usage = ''

            row = {
                "Task ID": task.id,
                "Name": task.name,
                "Period": task.p,
                "Reliability": task.r,  # Assuming 'reliability' field is present
                "Core ID": task.core_id,
                "Core Type": core_name,
                "Execution Time": execution_time,
                "Power Usage": power_usage,
                "Replica Count": task.replica_count,
                "Replica IDs": list(task.replica_ids),
                "Master Task ID": getattr(task, 'master_task_id', 'N/A'),
                'Schedule': task.schedule
            }
            data.append(row)

        # Convert data to a DataFrame
        df = pd.DataFrame(data)

        # Save to Excel
        output_path = f'{self.folder_name}reliability.csv'
        df.to_csv(output_path, index=False)
        print(f"Reliability report saved to {output_path}")

    def report_tasks_schedulability(self, core_mappings: list[list[TimedJob]], file_name: str):
        """
        Create a CSV report for each core, containing task details for each TimedJob. Each CSV file includes columns:
        task_id, job_id, arrival_time, deadline, start, end, execution time, remaining time.
        """
        # Create a directory for the reports

        # Process each core and generate a CSV file
        for core_id, core_jobs in enumerate(core_mappings):
            data = []
            for timed_job in sorted(core_jobs, key=attrgetter('start_time')):
                job = timed_job.job
                data.append({
                    "Task ID": job.task_id,
                    "Job ID": job.id,
                    "Timed Job ID": timed_job.id,
                    "Master": job.primary,
                    "Arrival Time": job.a,
                    "Deadline": job.d,
                    "Duration": job.t,
                    "Start Time": timed_job.start_time,
                    "End Time": timed_job.end_time,
                    "Execution Time": timed_job.end_time - timed_job.start_time,
                    "Fault At": timed_job.fault_at,
                    "Drop At": timed_job.drop_at,
                    "Remaining Time": max(0, job.t - (timed_job.end_time - timed_job.start_time))
                })

            # Create a DataFrame and save to CSV
            df = pd.DataFrame(data)
            core_name = f"schedulability_Core_{core_id + 1}_{self.cores[core_id].value}_{file_name}.csv"
            file_path = os.path.join(self.folder_name, core_name)
            df.to_csv(file_path, index=False)

    def report_core_powers(self, core_mappings: list[list[TimedJob]]):
        """
        Create a CSV report for each core, reporting power usage per ms from t=0 until t=hyper-period.
        Records task power usage intervals as dynamic + static power and idle intervals as static power only.
        """
        # Iterate over each core
        for core_id, timed_jobs in enumerate(core_mappings):
            core_type = self.cores[core_id]
            static_power = core_type.get_static_power()
            power_usage_data = []

            # Start time tracking from 0
            t = 0  # Current time step in ms

            # Iterate over timed jobs, recording idle and active intervals
            job_execution_times = {}
            for timed_job in timed_jobs:
                while t < timed_job.start_time:
                    power_usage_data.append({
                        "Time": t,
                        "Power": static_power,
                        "Status": "Idle"
                    })
                    t += 1

                while timed_job.start_time <= t < timed_job.end_time:
                    job = timed_job.job
                    if job.uuid in job_execution_times.keys():
                        job_execution_times[job.uuid] += 1
                    else:
                        job_execution_times[job.uuid] = 1

                    task = job.task

                    power_usage_data.append({
                        "Time": t,
                        "Power": static_power + task.trace[core_type][core_type.get_voltage_frequency_pairs()[-1]][
                            job_execution_times[job.uuid] - 1],
                        "Status": "Active"
                    })
                    t += 1
            # while t < util.calculate_hyper_period()
            # # After the last job, if there is remaining time, record it as an idle interval
            # if t < hyper_period:
            #     power_usage_data.append({
            #         "Interval Start (ms)": t,
            #         "Interval End (ms)": hyper_period,
            #         "Power Usage (W)": static_power,
            #         "Status": "Idle"
            #     })

            # Create a DataFrame and save to CSV
            df = pd.DataFrame(power_usage_data)
            file_path = os.path.join(self.folder_name, f'power_Core_{core_id + 1}_{core_type.value}_design.csv')
            df.to_csv(file_path, index=False)

    def report_runtime_power(self, power_report: list[list[dict]]):
        for core_id, report in enumerate(power_report):
            df = pd.DataFrame(report)
            file_path = os.path.join(self.folder_name,
                                     f'power_Core_{core_id + 1}_{self.cores[core_id].value}_runtime.csv')
            df.to_csv(file_path, index=False)
