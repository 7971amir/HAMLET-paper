import os
import csv
import random

import pandas as pd

from src.task import *
from src.task import Task

deadline_list = [2000, 4000, 6000, 8000, 10000, 12000, 16000, 24000, 30000, 36000, 48000]


# deadline_list = [400, 800, 1200, 1600, 2000, 2400, 3200]


def _random_utilization() -> float:
    """Generate a random float utilization between 0.15 and 0.30"""
    return 10 / 100
    # return random.randint(1, 5) / 100


def _read_csv_row_count_and_power(filepath: str) -> tuple:
    """
    Reads a CSV file and returns the number of rows (excluding the header)
    and the sum of the 'Runtime Dynamic' column.
    """
    row_count = 0
    total_power = 0.0
    power_trace = []

    with open(filepath, 'r') as f:
        reader = csv.DictReader(f)  # Use DictReader to access columns by name
        for row in reader:
            if 'Runtime Dynamic' in row:
                row_count += 1
                total_power += float(row['Runtime Dynamic'])  # Sum up the power values
                power_trace.append(float(row['Runtime Dynamic']))

    return row_count, total_power, power_trace  # Subtract 1 to exclude header row from count


def _calculate_period(t: int):
    """Calculate the task's period based on its runtime and utilization."""
    u = _random_utilization()
    p = int(t / u)
    deadline = deadline_list[-1]
    for i in deadline_list:
        if i >= p:
            deadline = i
            break

    # print(p, deadline)
    return deadline


def _generate_power_trace_for_voltage_frequency_pair(core: CoreType, max_run_time: int, max_power_trace: list[float],
                                                     name: str):
    voltage_frequency_pairs = core.get_voltage_frequency_pairs()
    power_trace_dict = {
        voltage_frequency_pairs[-1]: max_power_trace
    }
    for pair in voltage_frequency_pairs[0:len(voltage_frequency_pairs) - 1]:
        current_power_trace = [core.get_power_in_voltage_frequency_pair(p, pair) for p in max_power_trace]
        scale = int(1e8)
        max_power = int(max(current_power_trace) * scale)
        min_power = int(min(current_power_trace) * scale)
        for _ in range(core.get_time_in_voltage_frequency_pair(max_run_time, pair) - len(max_power_trace)):
            current_power_trace.append(random.randint(min_power, max_power) / scale)

        power_trace_dict[pair] = current_power_trace

    i = 0
    for pair in voltage_frequency_pairs:
        power_usage_data = []
        for p in power_trace_dict[pair]:
            power_usage_data.append({
                "Power": p,
            })

        df = pd.DataFrame(power_usage_data)
        file_path = os.path.join('mcpat/cortex-a15/power', f'power_{name}_{pair[1]}.csv')
        df.to_csv(file_path, index=False)
        i += 1

    return power_trace_dict


def _get_power_trace_for_voltage_frequency_pair(core: CoreType, name: str):
    base_path = 'mcpat'
    if core == CoreType.A15:
        base_path += '/cortex-a15/power/'
    else:
        base_path += '/cortex-a7/power/'

    power_trace_dict = {}
    for pair in core.get_voltage_frequency_pairs():
        power_trace = []
        path = base_path + f'power_{name}_{pair[1]}.csv'
        with open(path, 'r') as f:
            reader = csv.DictReader(f)  # Use DictReader to access columns by name
            for row in reader:
                if 'Power' in row:
                    power_trace.append(float(row['Power']))
        power_trace_dict[pair] = power_trace

    return power_trace_dict


def _get_RL_DVFS_mapping(file_name: str):
    dvfs = list(reversed([(2000000000, 1.1), (1750000000, 1.05,), (1500000000, 1), (1250000000, 0.95), (1000000000, 0.9)]))
    with open(file_name, 'r') as file:
        lines = file.readlines()[1:]  # Skip the header line

        # Dictionary to store the maximum q_value for each state_key
        max_q_values = {}

        for line in lines:
            parts = line.split()

            # Extract the columns from the line
            state_key = float(parts[1])

            # Manually parse the action_key as a tuple
            action_key = eval(parts[2] + parts[3])
            f = action_key[0]
            s = action_key[1]
            action_key = (s * 1000000000, f)

            q_value = float(parts[4])

            # Update the max q_value for the state_key
            if state_key not in max_q_values or q_value > max_q_values[state_key][1]:
                max_q_values[state_key] = (action_key, q_value)

    # Create a result dictionary with state_key and action_key having max q_value
    result_dict = {key: value[0] for key, value in max_q_values.items()}
    sorted_keys = sorted(result_dict.keys())
    for index, key in enumerate(sorted_keys):
        result_dict[index] = dvfs.index(result_dict[key])
        result_dict.pop(key)

    return result_dict


def _create_task_from_files(a7_file: str, a15_file: str, task_id: int) -> Task:
    """
    Creates a Task object using the runtimes and power values from A7 and A15 CSV files.
    """
    # Get runtime and power from A7 and A15 files
    a7_runtime, a7_power, a7_power_trace = _read_csv_row_count_and_power(a7_file)
    a15_runtime, a15_power, a15_power_trace = _read_csv_row_count_and_power(a15_file)

    # a7_power_trace_dict = _get_power_trace_for_voltage_frequency_pair(CoreType.A7, a7_runtime, a7_power_trace)
    # a15_power_trace_dict = _get_power_trace_for_voltage_frequency_pair(CoreType.A15, a15_runtime, a15_power_trace)

    name = a7_file.split('/')[-1].split('-')[1].split('.')[0]

    # Create Runtime objects with time and power values
    runtimes = [
        Runtime(CoreType.A7, a7_runtime, a7_power, _get_power_trace_for_voltage_frequency_pair(CoreType.A7, name)),
        Runtime(CoreType.A15, a15_runtime, a15_power, _get_power_trace_for_voltage_frequency_pair(CoreType.A15, name))
    ]
    rl_dvfs_mapping = _get_RL_DVFS_mapping(f'mcpat/cortex-a7/dvfs-lambda-9/{name}' + '.dvfs')

    name = f"{name}_{task_id % 8}"
    p = _calculate_period(a7_runtime)
    return Task(_id=task_id, name=name, period=p, runtimes=runtimes, primary=True, dvsf_mapping=rl_dvfs_mapping)


def _process_mcpat_files(a7: str, a15: str) -> dict[int, Task]:
    """Processes the CSV files from both folders and creates Task objects."""
    tasks = {}
    a7_files = [f for f in os.listdir(a7) if f.startswith("mcpat-") and f.endswith(".csv")]

    task_id = 0
    for a7_file in a7_files:
        a7_file_path = os.path.join(a7, a7_file)

        # Find the corresponding file in the a15 folder
        a15_file = a7_file.replace("cortex-a7", "cortex-a15")
        a15_file_path = os.path.join(a15, a15_file)

        if os.path.exists(a15_file_path):
            new_task = _create_task_from_files(a7_file_path, a15_file_path, task_id)
            tasks[task_id] = new_task
            task_id += 1
            # count = 8
            count = 45
            if new_task.t[CoreType.A7] < 500:
                # count = 32
                count = 90

            for i in range(count):
                new_task = _create_task_from_files(a7_file_path, a15_file_path, task_id)
                tasks[task_id] = new_task
                task_id += 1
        else:
            print(f"Warning: No corresponding A15 file found for {a7_file}")

    # for task in tasks.values():
    #     print(task.t[CoreType.A7]/ task.p, task.p)
    return tasks


def create_tasks() -> dict[int, Task]:
    a7_folder = "mcpat/cortex-a7"
    a15_folder = "mcpat/cortex-a15"

    return _process_mcpat_files(a7_folder, a15_folder)
