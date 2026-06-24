"""
DXDB Database Reader

This module provides a database interface for reading SQLite DXDB files.
It handles connections, queries, and data parsing for APEX data structures.
"""

import sqlite3
import struct
import json
from dataclasses import dataclass
from typing import List, Optional, Iterator, Tuple, Callable, Dict, Any
from datetime import datetime

try:
    import pandas as pd
except ImportError:  # Allow module use without pandas installed
    pd = None


class DataTypes:
    """Data type definitions for APEX data"""
    BYTES = 0x00
    WORDS = 0x01
    DWORDS = 0x02
    QWORDS = 0x03
    FLOATS = 0x04
    DOUBLES = 0x05
    CFLOATS = 0x06
    CDOUBLES = 0x07
    MESSAGES = 0x08
    STRUCTS = 0x09
    STRING = 0x0A
    INVALID = 0xFF

    @staticmethod
    def getDataType(typecode: int) -> str:
        """Extract data type from typecode (bits 8-15)"""
        dtype = (typecode >> 8) & 0xFF
        type_map = {
            DataTypes.BYTES: "BYTES",
            DataTypes.WORDS: "WORDS",
            DataTypes.DWORDS: "DWORDS",
            DataTypes.QWORDS: "QWORDS",
            DataTypes.FLOATS: "FLOATS",
            DataTypes.DOUBLES: "DOUBLES",
            DataTypes.CFLOATS: "CFLOATS",
            DataTypes.CDOUBLES: "CDOUBLES",
            DataTypes.MESSAGES: "MESSAGES",
            DataTypes.STRUCTS: "STRUCTS",
            DataTypes.STRING: "STRING",
        }
        return type_map.get(dtype, f"UNKNOWN({dtype})")
        
    @staticmethod
    def getDataTypeSize(dtype_str: str) -> Optional[int]:
        """Get byte size for a data type"""
        size_map = {
            "BYTES": 1,
            "WORDS": 2,
            "DWORDS": 4,
            "QWORDS": 8,
            "FLOATS": 4,
            "DOUBLES": 8,
            "CFLOATS": 8,
            "CDOUBLES": 16,
        }
        return size_map.get(dtype_str, None)


class MessageTypes:
    """Message type definitions for APEX data"""
    ERROR = 0x00
    SYSTEM = 0x01
    ENTRY = 0x02
    JSON = 0x03
    BSON = 0x04
    VECTOR = 0x05
    MATRIX = 0x06
    TENSOR = 0x07
    POINT2D = 0x08
    POINT3D = 0x09
    INVALID = 0xFF

    @staticmethod
    def getMessageType(typecode: int) -> str:
        """Extract message type from typecode (lower 8 bits)"""
        mtype = typecode & 0xFF
        type_map = {
            MessageTypes.ERROR: "ERROR",
            MessageTypes.SYSTEM: "SYSTEM",
            MessageTypes.ENTRY: "ENTRY",
            MessageTypes.JSON: "JSON",
            MessageTypes.BSON: "BSON",
            MessageTypes.VECTOR: "VECTOR",
            MessageTypes.MATRIX: "MATRIX",
            MessageTypes.TENSOR: "TENSOR",
            MessageTypes.POINT2D: "POINT2D",
            MessageTypes.POINT3D: "POINT3D",
        }
        return type_map.get(mtype, f"UNKNOWN({mtype})")


@dataclass
class Record:
    """Represents a record from DS_INDEX table"""
    ds_id: int
    api_version: str
    create_time: Optional[int]
    complete_time: Optional[int]
    graphJson: Optional[dict]
    tableJson: Optional[dict]
    
    def __str__(self) -> str:
        ctime = datetime.fromtimestamp(self.create_time / 1e9).strftime("%Y-%m-%d %H:%M:%S") if self.create_time and self.create_time > 0 else "UnknownCreateTime"
        cptime = datetime.fromtimestamp(self.complete_time / 1e9).strftime("%Y-%m-%d %H:%M:%S") if self.complete_time and self.complete_time > 0 else "UnknownCompleteTime"
        return f"Record {self.ds_id}: (API v{self.api_version}, Created: {ctime}, Completed: {cptime})"


@dataclass
class Datapoint:
    """Represents an event/datapoint from APEX_DATAPOINT table"""
    ds_id: int
    starttime: int
    endtime: int
    info: dict
    
    def __str__(self) -> str:
        stime = datetime.fromtimestamp(self.starttime / 1e9).strftime("%Y-%m-%d %H:%M:%S.%f") if self.starttime and self.starttime > 0 else "UnknownStart"
        etime = datetime.fromtimestamp(self.endtime / 1e9).strftime("%Y-%m-%d %H:%M:%S.%f") if self.endtime else "UnknownEnd"
        rtn = f"Record {self.ds_id}: ({stime} - {etime})"
        for key, value in self.info.items():
            rtn += f"\n\t{key}: {value}"
        return rtn


@dataclass
class DataSample:
    """Represents a single data sample with timestamp and value"""
    timestamp: int  # Nanoseconds since epoch
    value: any  # Can be numeric, string, bytes, or complex


@dataclass
class DataRow:
    """Represents a raw row from APEX_DATA table"""
    source_index: int
    stream_index: int
    starttime: int
    endtime: int
    delta: float
    typecode: int
    data_blob: bytes


class DxdbReader:
    """
    Database reader for DXDB files.
    
    Provides methods to query records, datapoints, and stream data samples.
    """
    
    def __init__(self, db_path: str):
        """
        Initialize the reader with a database file path.
        
        Args:
            db_path: Path to the .dxdb file
        """
        self.db_path = db_path
        self.connection: Optional[sqlite3.Connection] = None
        self.cursor: Optional[sqlite3.Cursor] = None
    
    def connect(self) -> bool:
        """
        Connect to the SQLite database.
        
        Returns:
            True if connection successful, False otherwise
        """
        try:
            self.connection = sqlite3.connect(self.db_path)
            self.cursor = self.connection.cursor()
            return True
        except sqlite3.Error as e:
            print(f"✗ Failed to connect to database: {e}")
            return False
    
    def disconnect(self):
        """Close the database connection"""
        if self.connection:
            self.connection.close()
    
    def __enter__(self):
        """Context manager entry"""
        self.connect()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        self.disconnect()
    
    def get_record_by_id(self, ds_id: int) -> Optional[Record]:
        """
        Query a specific record from DS_INDEX table by ds_id.
        
        Args:
            ds_id: The ds_id to query
        
        Returns:
            Record object or None if not found
        """
        try:
            query = "SELECT ds_id, api_version, create_time, complete_time, graph_json, tables_json FROM DS_INDEX WHERE ds_id = ?"
            self.cursor.execute(query, (ds_id,))
            row = self.cursor.fetchone()
            
            if row:
                return Record(
                    ds_id=row[0],
                    api_version=row[1],
                    create_time=row[2],
                    complete_time=row[3],
                    graphJson=json.loads(row[4]) if row[4] else None,
                    tableJson=json.loads(row[5]) if row[5] else None
                )
            return None
        except sqlite3.Error as e:
            print(f"✗ Failed to query record by ds_id: {e}")
            return None
    
    def get_all_records(self) -> List[Record]:
        """
        Query all records from DS_INDEX table.
        
        Returns:
            List of Record objects
        """
        try:
            query = "SELECT ds_id, api_version, create_time, complete_time, graph_json, tables_json FROM DS_INDEX"
            self.cursor.execute(query)
            rows = self.cursor.fetchall()
            
            records = [
                Record(
                    ds_id=row[0],
                    api_version=row[1],
                    create_time=row[2],
                    complete_time=row[3],
                    graphJson=json.loads(row[4]) if row[4] else None,
                    tableJson=json.loads(row[5]) if row[5] else None
                )
                for row in rows
            ]
            return records
        except sqlite3.Error as e:
            print(f"X Failed to query records: {e}")
            return []
    
    def get_all_datapoints(self) -> List[Datapoint]:
        """
        Query all datapoints/events from APEX_DATAPOINT table.
        
        Returns:
            List of Datapoint objects
        """
        try:
            query = "SELECT ds_id, starttime, endtime, info FROM APEX_DATAPOINT"
            self.cursor.execute(query)
            rows = self.cursor.fetchall()
            
            datapoints = [
                Datapoint(
                    ds_id=row[0],
                    starttime=row[1],
                    endtime=row[2],
                    info=json.loads(row[3]) if row[3] else {}
                )
                for row in rows
            ]
            return datapoints
        except sqlite3.Error as e:
            print(f"✗ Failed to query datapoints: {e}")
            return []
    
    def stream_data_rows(self, record_id: int, 
                        starttime: Optional[int] = None, 
                        endtime: Optional[int] = None) -> Iterator[DataRow]:
        """
        Stream raw data rows from APEX_DATA table.
        
        This method yields rows one at a time for memory-efficient processing.
        
        Args:
            record_id: The ds_id to query
            starttime: Optional start time filter (nanoseconds)
            endtime: Optional end time filter (nanoseconds)
        
        Yields:
            DataRow objects
        """
        try:
            query = f"""
                SELECT source_index, stream_index, starttime, endtime, delta, typecode, data
                FROM APEX_DATA
                WHERE ds_id = ?
                {"AND starttime >= ?" if starttime is not None else ""}
                {"AND endtime <= ?" if endtime is not None else ""}
                ORDER BY source_index, stream_index, starttime
            """
            params = [record_id]
            if starttime is not None:
                params.append(starttime)
            if endtime is not None:
                params.append(endtime)
            
            self.cursor.execute(query, tuple(params))
            
            while True:
                row = self.cursor.fetchone()
                if row is None:
                    break
                
                yield DataRow(
                    source_index=row[0],
                    stream_index=row[1],
                    starttime=row[2],
                    endtime=row[3],
                    delta=row[4],
                    typecode=row[5],
                    data_blob=row[6]
                )
                
        except sqlite3.Error as e:
            print(f"✗ Failed to stream data rows: {e}")
    
    def parse_data_samples(self, data_row: DataRow, isTimeDomain: bool = True) -> List[DataSample]:
        """
        Parse a DataRow into DataSample objects.
        
        Args:
            data_row: The DataRow to parse
            isTimeDomain: Flag indicating if the data is in the time domain
        Returns:
            List of DataSample objects
        """
        samples = []
        
        data_type_str = DataTypes.getDataType(data_row.typecode)
        message_type_str = MessageTypes.getMessageType(data_row.typecode)
        
        if message_type_str == "ENTRY":
            # Single sample
            value = self._parse_single_value(data_row.data_blob, data_type_str)
            if value is not None:
                samples.append(DataSample(timestamp=data_row.starttime, value=value))
                
        elif message_type_str in ("VECTOR", "POINT2D", "POINT3D"):
            # Multiple samples
            samples = self._parse_vector_values(
                data_row.data_blob, 
                data_type_str, 
                data_row.starttime, 
                data_row.delta,
                isTimeDomain
            )
        
        return samples
    
    def _parse_single_value(self, data_blob: bytes, data_type_str: str):
        """Parse a single value from binary data blob."""
        try:
            if data_type_str == "FLOATS":
                return struct.unpack('f', data_blob)[0]
            elif data_type_str == "DOUBLES":
                return struct.unpack('d', data_blob)[0]
            elif data_type_str == "WORDS":
                return struct.unpack('H', data_blob)[0]
            elif data_type_str == "DWORDS":
                return struct.unpack('I', data_blob)[0]
            elif data_type_str == "QWORDS":
                return struct.unpack('Q', data_blob)[0]
            elif data_type_str == "BYTES":
                return data_blob.hex()
            elif data_type_str == "STRING":
                return data_blob.decode('utf-8')
            elif data_type_str == "CFLOATS":
                real, imag = struct.unpack('ff', data_blob)
                return f"{real}+{imag}j"
            elif data_type_str == "CDOUBLES":
                real, imag = struct.unpack('dd', data_blob)
                return f"{real}+{imag}j"
            else:
                return None
        except Exception as e:
            print(f"✗ Error parsing single value: {e}")
            return None
    
    def _parse_vector_values(self, data_blob: bytes, data_type_str: str, 
                            starttime: int, delta: int, isTimeDomain: bool) -> List[DataSample]:
        """Parse multiple values from binary data blob."""
        samples = []
        try:
            dtypesize = DataTypes.getDataTypeSize(data_type_str)
            if dtypesize is None:
                return samples
            
            num_samples = len(data_blob) // dtypesize
            
            for i in range(num_samples):
                sample_data = data_blob[i*dtypesize:(i+1)*dtypesize]
                value = None
                
                if data_type_str == "FLOATS":
                    value = struct.unpack('f', sample_data)[0]
                elif data_type_str == "DOUBLES":
                    value = struct.unpack('d', sample_data)[0]
                elif data_type_str == "WORDS":
                    value = struct.unpack('H', sample_data)[0]
                elif data_type_str == "DWORDS":
                    value = struct.unpack('I', sample_data)[0]
                elif data_type_str == "QWORDS":
                    value = struct.unpack('Q', sample_data)[0]
                elif data_type_str == "BYTES":
                    value = sample_data.hex()
                elif data_type_str == "STRING":
                    value = sample_data.decode('utf-8')
                elif data_type_str == "CFLOATS":
                    real, imag = struct.unpack('ff', sample_data)
                    value = f"{real}+{imag}j"
                elif data_type_str == "CDOUBLES":
                    real, imag = struct.unpack('dd', sample_data)
                    value = f"{real}+{imag}j"
                
                if value is not None:
                    timestamp = starttime
                    if isTimeDomain:
                        timestamp = starttime + int(i * delta * 1e9)  # Convert delta to nanoseconds

                    samples.append(DataSample(timestamp=timestamp, value=value))
                    
        except Exception as e:
            print(f"✗ Error parsing vector values: {e}")
        
        return samples
    
    def apply_downsampling(self, samples: List[DataSample], 
                          method: str) -> Optional[DataSample]:
        """
        Apply downsampling to a list of samples.
        
        Args:
            samples: List of DataSample objects
            method: "min", "max", or "average"
        
        Returns:
            Single downsampled DataSample or None
        """
        if not samples:
            return None
        
        if method == "min":
            return min(samples, key=lambda x: x.value)
        elif method == "max":
            return max(samples, key=lambda x: x.value)
        elif method == "average":
            avg_value = sum(s.value for s in samples) / len(samples)
            return DataSample(timestamp=samples[0].timestamp, value=avg_value)
        else:
            return None

    def to_dataframe(self, record_id: int,
                     starttime: Optional[int] = None,
                     endtime: Optional[int] = None) -> "pd.DataFrame":
        """
        Load samples for a record into a pandas DataFrame.

        Args:
            record_id: The ds_id to query
            starttime: Optional start time filter (nanoseconds)
            endtime: Optional end time filter (nanoseconds)

        Returns:
            pandas.DataFrame with columns: source_name, stream_name,
            timestamp, value
        """
        self._ensure_pandas_available()

        record = self.get_record_by_id(record_id)
        name_map = self._build_logical_name_map(record)

        rows: List[Dict[str, Any]] = []
        for data_row in self.stream_data_rows(record_id, starttime, endtime):
            samples = self.parse_data_samples(data_row)
            key = (data_row.source_index, data_row.stream_index)
            source_name, stream_name = name_map.get(
                key,
                (f"source_{data_row.source_index}", f"stream_{data_row.stream_index}"),
            )
            for sample in samples:
                rows.append({
                    "source_name": source_name,
                    "stream_name": stream_name,
                    "timestamp": sample.timestamp,
                    "value": sample.value,
                })

        return pd.DataFrame(rows)

    def to_dataframe_grouped(self, record_id: int,
                             starttime: Optional[int] = None,
                             endtime: Optional[int] = None) -> "pd.DataFrame":
        """
        Load samples into a wide DataFrame keyed by timestamp.

        Columns are MultiIndex: (source_name, stream_name).
        """
        df = self.to_dataframe(record_id, starttime, endtime)
        if df.empty:
            return df

        return df.pivot_table(
            index="timestamp",
            columns=["source_name", "stream_name"],
            values="value",
            aggfunc="first",
        )

    @staticmethod
    def _ensure_pandas_available() -> None:
        if pd is None:
            raise ImportError("pandas is required for DataFrame output")

    @staticmethod
    def _build_logical_name_map(record: Optional[Record]) -> Dict[Tuple[int, int], Tuple[str, str]]:
        if not record or not record.graphJson:
            return {}

        name_map: Dict[Tuple[int, int], Tuple[str, str]] = {}
        datasources = record.graphJson.get("datasources", [])
        for source_idx, src in enumerate(datasources):
            source_name = src.get("logicalName") or src.get("name") or f"source_{source_idx}"
            streams = src.get("settings", {}).get("streams", [])
            for stream_idx, stream in enumerate(streams):
                stream_name = stream.get("logicalName") or stream.get("name") or f"stream_{stream_idx}"
                name_map[(source_idx, stream_idx)] = (source_name, stream_name)

        return name_map

    def get_logical_name_map(self, record: Optional[Record]) -> Dict[Tuple[int, int], Tuple[str, str]]:
        """Return a map of (source_index, stream_index) to logical names."""
        return self._build_logical_name_map(record)
