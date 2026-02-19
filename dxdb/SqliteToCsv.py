"""
SQLite DXDB to CSV Converter

This application converts SQLite database files (.dxdb) to CSV format with a structured layout:
- Folder per record/event
- Subfolder per source
- CSV file per channel with timestamp and data samples
"""

import os
import sys
import csv
from pathlib import Path
from typing import List, Tuple, Optional, Dict
from datetime import datetime

from DxdbReader import DxdbReader, Record, Datapoint, DataSample, DataRow


class DxdbConverter:
    """Main converter class for DXDB to CSV conversion"""
    
    def __init__(self, db_path: str):
        """
        Initialize the converter with a database file path.
        
        Args:
            db_path: Path to the .dxdb file
        """
        self.db_path = db_path
        self.db_reader = DxdbReader(db_path)
        self.export_type: Optional[str] = None  # "records" or "events"
        self.downsample_type: Optional[str] = None  # None, "min", "max", "average"
    
    def connect(self) -> bool:
        """
        Connect to the SQLite database.
        
        Returns:
            True if connection successful, False otherwise
        """
        if self.db_reader.connect():
            print(f"✓ Connected to database: {self.db_path}")
            return True
        return False
    
    def disconnect(self):
        """Close the database connection"""
        self.db_reader.disconnect()
        print("✓ Disconnected from database")
    
    def prompt_export_type(self) -> str:
        """
        Prompt user to choose between full records or events.
        
        Returns:
            "records" or "events"
        """
        print("\n" + "="*60)
        print("EXPORT TYPE SELECTION")
        print("="*60)
        print("1. Full Records")
        print("2. Events (Datapoints)")
        
        while True:
            choice = input("\nSelect export type (1 or 2): ").strip()
            if choice == "1":
                self.export_type = "records"
                return "records"
            elif choice == "2":
                self.export_type = "events"
                return "events"
            else:
                print("Invalid choice. Please enter 1 or 2.")
    
    def select_record(self) -> Optional[Record]:
        """
        Display available records and prompt user to select one.
        
        Returns:
            Selected Record object or None
        """
        records = self.db_reader.get_all_records()
        
        if not records:
            print("✗ No records found in database")
            return None
        
        print("\n" + "="*60)
        print("AVAILABLE RECORDS")
        print("="*60)
        
        for idx, record in enumerate(records, 1):
            create_date = datetime.fromtimestamp(record.create_time / 1e9).strftime("%Y-%m-%d %H:%M:%S") if record.create_time else "Unknown"
            print(f"{idx}. {record} - Created: {create_date}")
        
        while True:
            try:
                choice = int(input(f"\nSelect record (1-{len(records)}): ").strip())
                if 1 <= choice <= len(records):
                    selected = records[choice - 1]
                    print(f"✓ Selected: {selected}")
                    return selected
                else:
                    print(f"Invalid choice. Please enter a number between 1 and {len(records)}.")
            except ValueError:
                print("Invalid input. Please enter a number.")
    
    def select_datapoints(self) -> List[Datapoint]:
        """
        Display available datapoints and prompt user to select multiple.
        
        Returns:
            List of selected Datapoint objects
        """
        datapoints = self.db_reader.get_all_datapoints()
        
        if not datapoints:
            print("✗ No datapoints found in database")
            return []
        
        print("\n" + "="*60)
        print("AVAILABLE DATAPOINTS/EVENTS")
        print("="*60)
        
        for idx, dp in enumerate(datapoints, 1):
            print(f"{idx}. {dp}")
        
        print("\nEnter datapoint numbers separated by commas (e.g., 1,2,3) or 'all' for all datapoints")
        
        while True:
            choice = input("\nSelect datapoints: ").strip().lower()
            
            if choice == "all":
                print(f"✓ Selected all {len(datapoints)} datapoints")
                return datapoints
            
            try:
                indices = [int(x.strip()) for x in choice.split(",")]
                selected = []
                
                for idx in indices:
                    if 1 <= idx <= len(datapoints):
                        selected.append(datapoints[idx - 1])
                    else:
                        print(f"Invalid index: {idx}")
                        raise ValueError
                
                print(f"✓ Selected {len(selected)} datapoints")
                return selected
                
            except ValueError:
                print("Invalid input. Please enter valid datapoint numbers separated by commas.")
    
    def prompt_downsampling(self) -> Optional[str]:
        """
        Prompt user for downsampling preference.
        
        Returns:
            "min", "max", "average", or None (for full rate)
        """
        print("\n" + "="*60)
        print("DOWNSAMPLING SELECTION")
        print("="*60)
        print("1. Full Rate (No Downsampling)")
        print("2. Downsampled - Min")
        print("3. Downsampled - Max")
        print("4. Downsampled - Average")
        
        while True:
            choice = input("\nSelect export rate (1-4): ").strip()
            
            if choice == "1":
                self.downsample_type = None
                print("✓ Full rate export selected")
                return None
            elif choice == "2":
                self.downsample_type = "min"
                print("✓ Min downsampling selected")
                return "min"
            elif choice == "3":
                self.downsample_type = "max"
                print("✓ Max downsampling selected")
                return "max"
            elif choice == "4":
                self.downsample_type = "average"
                print("✓ Average downsampling selected")
                return "average"
            else:
                print("Invalid choice. Please enter 1-4.")
    
    def create_output_structure(self, base_name: str) -> Path:
        """
        Create the output folder structure.
        
        Args:
            base_name: Base name for the export (e.g., "Record_1" or "Event_1")
        
        Returns:
            Path to the created base directory
        """
        base_dir = Path(base_name)
        base_dir.mkdir(exist_ok=True)
        print(f"✓ Created output directory: {base_dir}")
        return base_dir
    
    def export_records(self):
        """
        Handle full record export workflow with streaming to avoid memory issues.
        """
        print("\n" + "="*60)
        print("EXPORTING FULL RECORDS")
        print("="*60)
        
        record = self.select_record()
        if not record:
            return
        
        self.prompt_downsampling()
        
        # Create output directory as Record_{ds_id}_{create_time} => Make the creation time human readable
        ctime = datetime.fromtimestamp(record.create_time / 1e9).strftime("%Y%m%d_%H%M%S") if record.create_time else "UnknownTime"
        output_dir = self.create_output_structure(f"Record_{record.ds_id}_{ctime}")
        
        # Stream data directly to CSV files
        print("\nStreaming data to CSV files...")
        self.stream_data_to_csv(record, output_dir, None, None)

    
    def _timestamp_to_irig(self, timestamp_ns: int) -> str:
        """
        Convert nanosecond timestamp to IRIG format: YYYY:DDD:HH:MM:SS.sss
        
        Args:
            timestamp_ns: Timestamp in nanoseconds since epoch
        
        Returns:
            IRIG formatted string
        """
        # Convert nanoseconds to seconds
        timestamp_s = timestamp_ns / 1.0e9
        dt = datetime.fromtimestamp(timestamp_s)
        
        # Calculate day of year
        day_of_year = dt.timetuple().tm_yday
        
        # Calculate milliseconds
        seconds = dt.second + (dt.microsecond / 1.0e6)
        
        # Format: YYYY:DDD:HH:MM:SS.sss
        return f"{dt.year}:{day_of_year:03d}:{dt.hour:02d}:{dt.minute:02d}:{seconds:02.6f}"
    
    def _timestamp_to_relative_seconds(self, timestamp_ns: int, reference_ns: int) -> float:
        """
        Convert timestamp to relative seconds from a reference time.
        
        Args:
            timestamp_ns: Timestamp in nanoseconds
            reference_ns: Reference timestamp in nanoseconds (typically record create time)
        
        Returns:
            Time in seconds relative to reference
        """
        return (timestamp_ns - reference_ns) / 1e9
    
    def stream_data_to_csv(self, record: Record, output_dir: Path, 
                          starttime: Optional[int] = None, endtime: Optional[int] = None):
        """
        Stream data from database directly to CSV files to handle large datasets efficiently.
        
        Args:
            record: The Record object containing metadata
            output_dir: Base output directory for CSV files
            starttime: Optional start time filter
            endtime: Optional end time filter
        """
        try:
            # Open file handles dictionary: {(source_idx, stream_idx): (file_handle, csv_writer, csv_path)}
            csv_files: Dict[Tuple[int, int], Tuple[object, csv.writer, Path]] = {}
            samples_written = {}
            
            print(f"  Processing database rows...")
            
            # Stream data rows from the database
            row_count = 0
            
            for data_row in self.db_reader.stream_data_rows(record.ds_id, starttime, endtime):
                row_count += 1
                if row_count % 1000 == 0:
                    print(f"  Processed {row_count} database rows...")
                
                source_idx = data_row.source_index
                stream_idx = data_row.stream_index
                
                # Ensure CSV file is open for this source/stream combination
                if (source_idx, stream_idx) not in csv_files:
                    src = record.graphJson["datasources"][source_idx]
                    logicalName = src["logicalName"]
                    stream = src["settings"]["streams"][stream_idx]
                    streamLogicalName = stream["logicalName"]
                    units = stream["units"]
                    unitName = units[0]["name"]
                    isTimeDomain = unitName.lower() == "seconds" or unitName.lower() == 's'
                    
                    # Create subdirectory for source
                    source_dir = output_dir / logicalName
                    source_dir.mkdir(exist_ok=True)
                    
                    # Create CSV file for stream
                    csv_file_path = source_dir / f"{streamLogicalName}.csv"
                    file_handle = open(csv_file_path, "w", newline='', buffering=1024*1024)  # 1MB buffer
                    csv_writer = csv.writer(file_handle)
                    csv_writer.writerow(["Time", "IRIG", streamLogicalName])
                    
                    csv_files[(source_idx, stream_idx)] = (file_handle, csv_writer, csv_file_path)
                    samples_written[(source_idx, stream_idx)] = 0
                
                _, csv_writer, _ = csv_files[(source_idx, stream_idx)]
                
                # Parse the data row into samples
                samples = self.db_reader.parse_data_samples(data_row, isTimeDomain=isTimeDomain)
                
                if not samples:
                    continue
                
                # Apply downsampling if requested
                if self.downsample_type and len(samples) > 1:
                    downsampled = self.db_reader.apply_downsampling(samples, self.downsample_type)
                    if downsampled:
                        samples = [downsampled]
                
                # Write samples to CSV
                for sample in samples:
                    time_s = self._timestamp_to_relative_seconds(sample.timestamp, record.create_time)
                    irig = self._timestamp_to_irig(sample.timestamp)
                    csv_writer.writerow([f"{time_s:.6f}", irig, sample.value])
                    samples_written[(source_idx, stream_idx)] += 1
            
            # Close all file handles and report
            print(f"\n  Finalizing CSV files...")
            for (source_idx, stream_idx), (file_handle, _, csv_path) in csv_files.items():
                file_handle.close()
                count = samples_written[(source_idx, stream_idx)]
                print(f"  ✓ Exported Source {source_idx} Stream {stream_idx}: {count:,} samples -> {csv_path}")
            
            print(f"  ✓ Total: {row_count:,} database rows processed")
                
        except Exception as e:
            print(f"✗ Failed to stream data: {e}")
            # Close any open files on error
            if csv_files:
                for file_handle, _, _ in csv_files.values():
                    file_handle.close()
    
    def export_datapoints(self):
        """
        Handle datapoint/event export workflow with streaming.
        """
        print("\n" + "="*60)
        print("EXPORTING EVENTS/DATAPOINTS")
        print("="*60)
        
        datapoints = self.select_datapoints()
        if not datapoints:
            return
        
        self.prompt_downsampling()
        
        # Process each selected datapoint
        for idx, datapoint in enumerate(datapoints, 1):
            # Get the record for this datapoint to access the graphJson and tableJson for source and stream names
            record = self.db_reader.get_record_by_id(datapoint.ds_id)
            if not record:
                print(f"✗ Record not found for datapoint ds_id: {datapoint.ds_id}")
                continue

            print(f"\nProcessing datapoint {idx}/{len(datapoints)}: {datapoint}")

            eventNumber = datapoint.info.get("eventNumber", "UnknownEvent")
            eventFlag = datapoint.info.get("flag", "UnknownFlag")
            eventTime = datetime.fromtimestamp(datapoint.starttime / 1e9).strftime("%Y%m%d_%H%M%S")
            
            # Create output directory for this datapoint
            ctime = datetime.fromtimestamp(record.create_time / 1e9).strftime("%Y%m%d_%H%M%S") if record.create_time else "UnknownTime"
            base_dir = self.create_output_structure(f"Record_{record.ds_id}_{ctime}")
            output_dir = base_dir / f"Event_{eventNumber}_{eventFlag}_{eventTime}"
            output_dir.mkdir(exist_ok=True)
            
            # Stream data for this datapoint's time range
            print(f"  Streaming data for time range: {datapoint.starttime} - {datapoint.endtime}")
            self.stream_data_to_csv(record, output_dir, datapoint.starttime, datapoint.endtime)
            print(f"  ✓ Completed export for datapoint {idx}/{len(datapoints)}")
                
    def run(self):
        """
        Main execution flow for the converter.
        """
        print("\n" + "="*60)
        print("SQLite DXDB to CSV Converter")
        print("="*60)
        
        # Verify file exists
        if not os.path.exists(self.db_path):
            print(f"✗ Database file not found: {self.db_path}")
            return
        
        # Connect to database
        if not self.connect():
            return
        
        try:
            # Get export type from user
            export_type = self.prompt_export_type()
            
            # Execute appropriate export workflow
            if export_type == "records":
                self.export_records()
            else:  # events
                self.export_datapoints()
            
            print("\n" + "="*60)
            print("Export Process Complete")
            print("="*60)
            
        finally:
            self.disconnect()


def main():
    """
    Main entry point for the application.
    """
    print("\n" + "="*60)
    print("Welcome to SQLite DXDB to CSV Converter")
    print("="*60)
    
    # Prompt user for database file
    db_path = input("\nEnter the path to your .dxdb file: ").strip()
    
    if not db_path:
        print("✗ No file path provided. Exiting.")
        return
    
    # Remove quotes if user included them
    db_path = db_path.strip('"\'')
    
    # Create converter and run
    converter = DxdbConverter(db_path)
    converter.run()


if __name__ == "__main__":
    main()
