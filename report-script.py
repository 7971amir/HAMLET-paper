import os
import re

import pandas as pd

# Define the folder path
folder_path = './report/motivation/8cores-45tasks'


# Function to extract core number from filename
def extract_core_number(file_name):
    match = re.search(r'power_Core_(\d+)_.*_runtime\.csv', file_name)
    return int(match.group(1)) if match else float('inf')  # Use 'inf' if no core number is found


# Function to process all matching CSV files
def process_csv_files(folder_path):
    # Ensure the folder exists
    if not os.path.exists(folder_path):
        print(f"Folder '{folder_path}' not found.")
        return

    # List to store individual file results
    results = []
    overall_power_values = []

    # Get and sort matching files by core number
    matching_files = [f for f in os.listdir(folder_path) if f.startswith('power_Core_') and f.endswith('_runtime.csv')]
    matching_files.sort(key=extract_core_number)

    # Process each file
    for file_name in matching_files:
        # Construct full file path
        file_path = os.path.join(folder_path, file_name)

        # Read the CSV file
        try:
            df = pd.read_csv(file_path)

            # Ensure the 'Power' column exists
            if 'Power' in df.columns:
                max_power = df['Power'].max()
                mean_power = df['Power'].mean()

                # Add individual file stats
                results.append({
                    'File': file_name,
                    'Core ID': extract_core_number(file_name),
                    'Max Power': max_power,
                    'Mean Power': mean_power
                })

                # Collect all Power values for overall stats
                overall_power_values.extend(df['Power'].values)
            else:
                print(f"'Power' column not found in {file_name}.")
        except Exception as e:
            print(f"Error reading {file_name}: {e}")

    # Convert results to a DataFrame for individual stats
    if results:
        results_df = pd.DataFrame(results).sort_values(by='Core ID')
        print("Summary of Power Statistics per File:")
        print(results_df)

        # Calculate overall max and mean
        overall_max = max(overall_power_values)
        overall_mean = sum(overall_power_values) / len(overall_power_values)

        print("\nOverall Power Statistics:")
        print(f"Overall Max Power: {overall_max}")
        print(f"Overall Mean Power: {overall_mean}")
    else:
        print("No matching files found or no valid data to process.")


# Run the function
process_csv_files(folder_path)