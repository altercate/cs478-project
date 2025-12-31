import pandas as pd
import logging
import os
from datetime import datetime

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Define input and output filenames
INPUT_FILENAME = "usage_log_new_mastery.csv"
OUTPUT_FILENAME = "merged_usage_log_new_mastery.csv"

# Define metrics that need daily aggregation by email
DAILY_AGGREGATED_METRICS = ['time_spent_daily', 'hint_generated_daily']

def aggregate_daily_metric(df, metric_type):
    """Helper function to aggregate a specific daily metric by user_email and date."""
    metric_df = df[df['metric_type'] == metric_type].copy()
    if metric_df.empty:
        logging.info(f'No "{metric_type}" metrics found to aggregate.')
        return pd.DataFrame()

    logging.info(f'Processing "{metric_type}" metrics...')
    # Ensure timestamp is parsed correctly to extract date
    try:
        metric_df['date'] = pd.to_datetime(metric_df['timestamp']).dt.date
    except ValueError:
        logging.warning(f"Could not parse all timestamps for {metric_type} in standard format. Trying errors='coerce'")
        metric_df['date'] = pd.to_datetime(metric_df['timestamp'], errors='coerce').dt.date
        metric_df.dropna(subset=['date'], inplace=True)

    # Group by email and date, then sum the 'value'
    merged_metric = metric_df.groupby(['user_email', 'date'])['value'].sum().reset_index()
    logging.info(f"Aggregated {metric_type} into {len(merged_metric)} rows.")

    # Reconstruct the dataframe to match the original structure
    merged_metric['metric_type'] = metric_type
    merged_metric['timestamp'] = pd.to_datetime(merged_metric['date']).dt.strftime('%Y-%m-%dT00:00:00Z')
    
    # Add back other columns present in the original df, filled with None
    original_cols = df.columns
    for col in original_cols:
        if col not in merged_metric.columns:
            merged_metric[col] = None

    # Ensure column order matches the original
    merged_metric = merged_metric[original_cols]
    return merged_metric

def merge_usage_data(input_filepath, output_filepath):
    """
    Reads the usage log, merges daily metrics (time spent, hints) by email and date,
    keeps other metrics as is (already mapped to email), and saves
    the consolidated data to a new CSV file.
    """
    try:
        logging.info(f"Reading input file: {input_filepath}")
        df = pd.read_csv(input_filepath)
        logging.info(f"Read {len(df)} rows from {input_filepath}")

        # Separate metrics that need aggregation from those that don't
        other_metrics_df = df[~df['metric_type'].isin(DAILY_AGGREGATED_METRICS)].copy()
        
        aggregated_dfs = []
        # Process each daily aggregated metric
        for metric_type in DAILY_AGGREGATED_METRICS:
            agg_df = aggregate_daily_metric(df, metric_type)
            if not agg_df.empty:
                aggregated_dfs.append(agg_df)

        # Concatenate the aggregated data with the other metrics
        if aggregated_dfs:
            final_df = pd.concat(aggregated_dfs + [other_metrics_df], ignore_index=True)
            logging.info("Concatenated aggregated daily data with other metrics.")
        else:
            logging.info("No daily metrics found to aggregate. Using original data for other metrics.")
            final_df = other_metrics_df

        # Sort for better readability (optional)
        final_df.sort_values(by=['user_email', 'timestamp'], inplace=True)

        # Save the merged data
        logging.info(f"Saving merged data to {output_filepath}")
        final_df.to_csv(output_filepath, index=False)
        logging.info(f"Successfully saved merged data with {len(final_df)} rows.")

    except FileNotFoundError:
        logging.error(f"Error: Input file not found at {input_filepath}")
    except Exception as e:
        logging.error(f"An unexpected error occurred: {e}")

if __name__ == "__main__":
    # Assuming the script is run from the 'be' directory or 'be/app/utils'
    # Adjust path if necessary
    script_dir = os.path.dirname(os.path.abspath(__file__))
    # Assume usage_log.csv is in the SAME directory as the script
    input_file = os.path.join(script_dir, INPUT_FILENAME)
    output_file = os.path.join(script_dir, OUTPUT_FILENAME)
    
    # If running from 'be' directory directly, adjust paths:
    # input_file = os.path.join("app", "utils", INPUT_FILENAME)
    # output_file = os.path.join("app", "utils", OUTPUT_FILENAME)
    
    logging.info("Starting usage log merging process...")
    merge_usage_data(input_file, output_file)
    logging.info("Merging process finished.") 