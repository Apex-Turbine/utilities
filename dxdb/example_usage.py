"""
Example usage of DxdbReader for custom Python processing

This demonstrates how to use the DxdbReader class to read DXDB files
and process the data programmatically rather than exporting to CSV.
"""

from DxdbReader import DxdbReader, DataSample
from typing import List, Dict
import os

def example_read_all_records(db_path: str):
    """Example: Get all records and print their metadata"""
    with DxdbReader(db_path) as reader:
        records = reader.get_all_records()
        
        print(f"Found {len(records)} records in database:")
        for record in records:
            print(f"\n{record}")
            if record.graphJson:
                datasources = record.graphJson.get("datasources", [])
                print(f"  Data sources: {len(datasources)}")
                for idx, ds in enumerate(datasources):
                    print(f"    [{idx}] {ds.get('name', 'Unknown')}")


def example_stream_and_process(db_path: str, record_id: int):
    """Example: Stream data and perform custom processing"""
    with DxdbReader(db_path) as reader:
        # Get the record metadata
        record = reader.get_record_by_id(record_id)
        if not record:
            print(f"Record {record_id} not found")
            return

        name_map = reader.get_logical_name_map(record)
        
        print(f"Processing {record}")
        
        # Dictionary to accumulate samples by source/stream
        data_by_channel: Dict[tuple, List[DataSample]] = {}
        
        # Stream data rows (memory efficient)
        for data_row in reader.stream_data_rows(record_id):
            key = (data_row.source_index, data_row.stream_index)
            
            # Parse the row into samples
            samples = reader.parse_data_samples(data_row)
            
            if key not in data_by_channel:
                data_by_channel[key] = []
            
            data_by_channel[key].extend(samples)
        
        # Process the collected data
        print(f"\nCollected data for {len(data_by_channel)} channels:")
        for (source_idx, stream_idx), samples in data_by_channel.items():
            if samples:
                values = [s.value for s in samples]
                source_name, stream_name = name_map.get(
                    (source_idx, stream_idx),
                    (f"source_{source_idx}", f"stream_{stream_idx}"),
                )
                print(f"  Source {source_name}, Stream {stream_name}:")
                print(f"    Samples: {len(samples)}")
                print(f"    Min: {min(values)}")
                print(f"    Max: {max(values)}")
                print(f"    Avg: {sum(values) / len(values)}")


def example_downsample_data(db_path: str, record_id: int):
    """Example: Read and downsample data on-the-fly"""
    with DxdbReader(db_path) as reader:
        record = reader.get_record_by_id(record_id)
        if not record:
            return

        name_map = reader.get_logical_name_map(record)
        
        print(f"Downsampling data from {record}")
        
        for data_row in reader.stream_data_rows(record_id):
            samples = reader.parse_data_samples(data_row)
            
            if len(samples) > 1:
                # Apply downsampling
                min_sample = reader.apply_downsampling(samples, "min")
                max_sample = reader.apply_downsampling(samples, "max")
                avg_sample = reader.apply_downsampling(samples, "average")
                
                source_name, stream_name = name_map.get(
                    (data_row.source_index, data_row.stream_index),
                    (f"source_{data_row.source_index}", f"stream_{data_row.stream_index}"),
                )
                print(f"Source {source_name}, Stream {stream_name}:")
                print(f"  Original samples: {len(samples)}")
                print(f"  Min value: {min_sample.value}")
                print(f"  Max value: {max_sample.value}")
                print(f"  Avg value: {avg_sample.value}")


def example_get_datapoints(db_path: str):
    """Example: Query and list all datapoints/events"""
    with DxdbReader(db_path) as reader:
        datapoints = reader.get_all_datapoints()
        
        print(f"Found {len(datapoints)} datapoints:")
        for dp in datapoints:
            print(f"\n{dp}")


def example_process_specific_timerange(db_path: str, record_id: int, 
                                       start_ns: int, end_ns: int):
    """Example: Process data within a specific time range"""
    with DxdbReader(db_path) as reader:
        record = reader.get_record_by_id(record_id)
        if not record:
            return
        
        print(f"Processing time range {start_ns} to {end_ns}")
        
        sample_count = 0
        for data_row in reader.stream_data_rows(record_id, start_ns, end_ns):
            samples = reader.parse_data_samples(data_row)
            sample_count += len(samples)
        
        print(f"Found {sample_count} samples in time range")


def example_dataframe_usage(db_path: str, record_id: int):
    """Example: Load samples into a pandas DataFrame"""
    with DxdbReader(db_path) as reader:
        df = reader.to_dataframe(record_id)
        print(f"DataFrame rows: {len(df):,}")
        if not df.empty:
            print(df.head(5))

        df_wide = reader.to_dataframe_grouped(record_id)
        print(f"Wide DataFrame shape: {df_wide.shape}")


def example_datapoint_dataframe(db_path: str, datapoint_index: int = 0):
    """Example: Load a datapoint time range into a DataFrame"""
    with DxdbReader(db_path) as reader:
        datapoints = reader.get_all_datapoints()
        if not datapoints:
            print("No datapoints found")
            return

        if datapoint_index < 0 or datapoint_index >= len(datapoints):
            print(f"Invalid datapoint index: {datapoint_index}")
            return

        dp = datapoints[datapoint_index]
        print(f"Loading datapoint {datapoint_index}: {dp}")

        df = reader.to_dataframe(dp.ds_id, dp.starttime, dp.endtime)
        print(f"Datapoint DataFrame rows: {len(df):,}")
        if not df.empty:
            print(df.head(5))




if __name__ == "__main__":
    # Example usage
    import sys
    
    #Get database path from command line or use default
    db_path = sys.argv[1] if len(sys.argv) > 1 else None
    if not db_path:
        #Get Path from the user interactively
        db_path = input("Enter path to DXDB file: ").strip()
    
    if not db_path or not os.path.isfile(db_path):
        print("Invalid file path. Please provide a valid DXDB file.")
        sys.exit(1)
    
    # Run examples and validate basic execution
    record_id = 1

    example_runners = [
        ("read_all_records", lambda: example_read_all_records(db_path)),
        ("stream_and_process", lambda: example_stream_and_process(db_path, record_id)),
        ("downsample_data", lambda: example_downsample_data(db_path, record_id)),
        ("get_datapoints", lambda: example_get_datapoints(db_path)),
        ("dataframe_usage", lambda: example_dataframe_usage(db_path, record_id)),
        ("datapoint_dataframe", lambda: example_datapoint_dataframe(db_path, datapoint_index=0)),
    ]

    failures = 0
    for name, run in example_runners:
        print("\n" + "-" * 60)
        print(f"Running example: {name}")
        try:
            run()
            print(f"✓ {name} completed")
        except Exception as exc:
            failures += 1
            print(f"✗ {name} failed: {exc}")

    print("\n" + "=" * 60)
    if failures:
        print(f"Validation complete with {failures} failure(s)")
    else:
        print("Validation complete with no failures")
