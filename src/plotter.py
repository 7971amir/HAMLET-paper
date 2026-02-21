import os

from matplotlib import pyplot as plt

from src.scheduler import TimedJob
from src.task import CoreType


class Plotter:
    def __init__(self, core_mappings: list[list[TimedJob]], cores: list[CoreType], report_folder: str):
        self.core_mappings = core_mappings
        self.cores = cores
        self.report_folder = report_folder

        # Create the report directory if it doesn't exist
        os.makedirs(self.report_folder, exist_ok=True)

    def plot(self, file_name: str) -> None:
        """
        Plot each core independently in a separate file.
        Use alternating color groups for each core. First group uses red and purple,
        the second group uses green and blue.
        """
        # Define two color groups
        color_group_1 = ['red', 'purple']
        color_group_2 = ['green', 'blue']

        # Assign colors to tasks based on alternating between color groups
        task_colors = {}

        # Iterate through each core and create a separate plot
        for core_id, (core_jobs, core_type) in enumerate(zip(self.core_mappings, self.cores)):
            plt.figure(figsize=(10, 6))  # Create a new figure for each core
            ax = plt.gca()

            current_y = 0  # Initial y-position

            for timed_job in core_jobs:
                job = timed_job.job
                if job.primary:
                    current_color_group = color_group_2
                else:
                    current_color_group = color_group_1

                task_id = job.task_id

                # Assign a color from the chosen group for this task if not already assigned
                if task_id not in task_colors:
                    task_colors[task_id] = current_color_group[len(task_colors) % len(current_color_group)]

                color = task_colors[task_id]

                # Plot the job as a horizontal bar
                ax.broken_barh([(timed_job.start_time, timed_job.end_time - timed_job.start_time)],
                               (current_y, 0.8),
                               facecolors=color,
                               edgecolor='black')

                # Move to the next position for the next job
                current_y += 1
            if core_jobs:
                max_time = max(timed_job.end_time for timed_job in core_jobs)
            else:
                max_time = 0
            ax.set_xticks(range(0, int(max_time) + 2000, 2000))
            # Set plot titles and labels
            ax.set_xlabel("Time")
            ax.set_ylabel("Tasks")
            ax.set_title(f"Core {core_id + 1} ({core_type.name})")
            ax.grid(True)

            # Save the plot as an image
            plt.tight_layout()
            plt.savefig(os.path.join(self.report_folder, f"core_{core_id + 1}_{file_name}.png"))
            plt.close()  # Close the figure to free up memory
