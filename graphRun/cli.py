import argparse
import json
import os
import sys
import tempfile
import time
import socket
import threading
import cmd
import numpy as np
os.environ["OPENBLAS_NUM_THREADS"] = "1"

# Adjust imports to local libraries FIRST to prevent DLL conflicts with PyQt6/pyqtgraph
try:
    import phoenixpy
    from phoenixpy import componentLibrary, componentManager, phoenixJson, phoenixLic, eventManager
    # Pre-initialize the library manager so its DLLs load before PyQt
    lib_mgr = componentLibrary.getComponentLibraryManager()
    for component_dir in phoenixpy.default_component_dirs:
        lib_mgr.addPath(component_dir.encode("utf-8"))
    # Force load of adapters
    _ = lib_mgr.getAdapters()
except ImportError:
    print("Warning: phoenixpy not found. Graph execution will fail.")

try:
    import pyqtgraph as pg
    from pyqtgraph.Qt import QtWidgets, QtCore
except ImportError:
    print("Warning: pyqtgraph or PyQt/PySide not found. Plotting will fail.")

# Add dxdb to path
dxdb_path = r"E:\Repos\utilities\dxdb"
if dxdb_path not in sys.path:
    sys.path.append(dxdb_path)

try:
    import DxdbReader
except ImportError as e:
    print(f"Warning: dxdb package not found: {e}")

APP_LICENSE_NAME = "GraphCLI"

def get_licenser():
    licenser = phoenixLic.PhoenixLic.instance()
    app_uuid = b"12345678-1234-5678-1234-567812345678"
    app_name = APP_LICENSE_NAME.encode('utf-8')
    app_version = b"1.0.0"
    host_name = socket.gethostname().encode('utf-8')
    try:
        host_ip = socket.gethostbyname(socket.gethostname()).encode('utf-8')
    except:
        host_ip = b"127.0.0.1"
    process_id = os.getpid()
    
    licenser.setAppInfo(app_uuid, app_name, app_version, host_name, host_ip, process_id)
    licenser.connect()
    if not licenser.isConnected():
        print("Could not connect to APEX License Manager.")
    return licenser


class FinishListener(eventManager.EventHandler):
    def __init__(self):
        super().__init__()
        self.finished = False
        self.error = False
        self.failure_reason = ""
    def handleEvent(self, event):
        try:
            s = event.getJsonString()
            if hasattr(s, 'decode'): s = s.decode()
            d = json.loads(s)
            msg = d.get('message', '')
            source = d.get('source', 'Unknown')
            lvl = d.get('level', 0)
            
            # Print ALL events for debugging
            print(f"[EVENT Lvl:{lvl}] [{source}] {msg}", flush=True)
            
            if 'stopped' in msg.lower() or 'end of file' in msg.lower() or 'complete' in msg.lower():
                self.finished = True
                
            # LVL_MAJOR is 4, monitor for errors at level Major
            if d.get('type', '') == 'error' and lvl >= 4:
                self.error = True
                self.failure_reason = f"[{source}] {msg}"
                print(f"\nGraph Major Error: {self.failure_reason}\n", flush=True)
        except:
            pass

def run_graph(graph_data):
    # Register phoenix components
    lib_mgr = componentLibrary.getComponentLibraryManager()
    for component_dir in phoenixpy.default_component_dirs:
        lib_mgr.addPath(component_dir.encode("utf-8"))

    manager = componentManager.ComponentManager(b"GraphCLI")
    listener = FinishListener()
    
    # DO NOT attach listener yet to avoid GIL deadlocks from async C++ threads!
    # manager.addEventHandler(listener)
    
    print("Default component dirs:", phoenixpy.default_component_dirs, flush=True)
    print("Total adapters before parseGraph:", len(lib_mgr.getAdapters()), flush=True)
    
    graph_json_str = json.dumps(graph_data).encode("utf-8")
    with open("debug_graph.json", "wb") as f:
        f.write(graph_json_str)
    phoenix_graph = phoenixJson.getJson(graph_json_str)
    
    print("Calling parseGraph...", flush=True)
    manager.parseGraph(phoenix_graph)
    print("parseGraph complete.", flush=True)
    print("Calling setup...", flush=True)
    manager.setup()
    print("setup complete.", flush=True)
    
    # Export the post-setup graph
    try:
        out_gj = manager.getGraph()
        nj = phoenixpy.graphJson.GraphToJson(out_gj)
        updated_graph_str = phoenixpy.phoenixJson.getJsonString(nj).decode('utf-8')
        with open("debug_graph_post_setup.json", "w") as f:
            json.dump(json.loads(updated_graph_str), f, indent=4)
        print("Saved post-setup graph to debug_graph_post_setup.json", flush=True)
    except Exception as e:
        print(f"Failed to save post-setup graph: {e}", flush=True)

    print("Calling start...", flush=True)
    manager.start()
    print("start complete.", flush=True)
    
    # NOW attach the listener so it can capture events during processing!
    manager.addEventHandler(listener)
    
    print("Graph running. Waiting for execution to complete...", flush=True)
    poll_count = 0
    while True:
        if listener.error:
            print(f"Aborting execution due to major error: {listener.failure_reason}", flush=True)
            break

        try:
            req_json = phoenixpy.phoenixJson.getJson(json.dumps({'type': 'request', 'target': '*', 'request': 'status'}).encode('utf-8'))
            resp = manager.sendRequest(req_json)
            if resp:
                resp_str = resp.getJsonString().decode('utf-8')
                resp_data = json.loads(resp_str)
                
                # Print periodic status check for debugging
                if poll_count % 5 == 0:
                    print(f"--- Periodic Status Check ---")
                    for comp in resp_data:
                        cname = comp.get("source", "Unknown")
                        cstatus = comp.get("result", {}).get("data", {}).get("status", "")
                        print(f"  Component: {cname} | Status: {cstatus}")
                    print("-----------------------------", flush=True)
                poll_count += 1
                
                any_complete = False
                has_components = False
                for comp in resp_data:
                    has_components = True
                    status = comp.get("result", {}).get("data", {}).get("status", "")
                    if status in ["completed", "error"]:
                        any_complete = True
                        break
                
                if has_components and any_complete:
                    print("A component has reported completion. Graph execution finished successfully.")
                    break
        except Exception as e:
            print(f"Error polling status: {e}")
            break
            
        time.sleep(1.0)
        
    print("Graph execution complete.")
    try:
        manager.stop()
    except:
        pass





# --- Plotting and Interactive CLI ---

try:
    class BlockScrubberPlot(QtWidgets.QWidget):
        def __init__(self, title, ptype, rows_data, times, deltas, stream_units=None):
            super().__init__()
            self.setWindowTitle(title)
            self.ptype = ptype
            self.rows_data = rows_data
            self.times = times
            self.deltas = deltas
            self.stream_units = stream_units or []
            self.current_idx = 0
            
            layout = QtWidgets.QVBoxLayout(self)
            self.plot_widget = pg.PlotWidget()
            layout.addWidget(self.plot_widget)
            
            # Scrubber slider
            self.slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
            self.slider.setMinimum(0)
            self.slider.setMaximum(max(0, len(rows_data) - 1))
            self.slider.valueChanged.connect(self.on_slider_changed)
            layout.addWidget(self.slider)
            
            # Label
            self.label = QtWidgets.QLabel()
            layout.addWidget(self.label)
            
            self.update_plot()
            self.resize(800, 600)
            self.show()

        def on_slider_changed(self, val):
            self.current_idx = val
            self.update_plot()
            
        def update_plot(self):
            self.plot_widget.clear()
            if not self.rows_data or self.current_idx >= len(self.rows_data):
                return
                
            row_vals = self.rows_data[self.current_idx]
            t = self.times[self.current_idx] / 1e9 if self.current_idx < len(self.times) else 0.0
            delta = self.deltas[self.current_idx] if self.current_idx < len(self.deltas) else 1.0
            self.label.setText(f"Block {self.current_idx+1}/{len(self.rows_data)} | Time: {t:.4f} s | Delta: {delta:.4f}")
            
            if self.ptype == "scope":
                x = np.arange(len(row_vals)) * delta
                self.plot_widget.plot(x, row_vals, pen='y')
                x_label = self.stream_units[0] if len(self.stream_units) > 0 else ("Frequency (Hz)" if delta != 1.0 else "Sample Index")
                self.plot_widget.setLabel('bottom', x_label)
                y_label = self.stream_units[1] if len(self.stream_units) > 1 else "Magnitude"
                self.plot_widget.setLabel('left', y_label)

            elif self.ptype == "peak":
                if len(row_vals) % 3 == 0 and len(row_vals) > 0:
                    pts = np.array(row_vals).reshape(-1, 3)
                    freqs = pts[:, 0]
                    mags = pts[:, 1]
                    scatter = pg.ScatterPlotItem(x=freqs, y=mags, pen=pg.mkPen(None), brush=pg.mkBrush(255, 255, 255, 120), size=10)
                    self.plot_widget.addItem(scatter)
                    x_label = self.stream_units[0] if len(self.stream_units) > 0 else "Frequency (Hz)"
                    self.plot_widget.setLabel('bottom', x_label)
                    y_label = self.stream_units[1] if len(self.stream_units) > 1 else "Magnitude"
                    self.plot_widget.setLabel('left', y_label)


    class PlotManager(QtCore.QObject):
        # times, values, ptype, rows_data, deltas, stream_units
        plot_signal = QtCore.Signal(object, object, str, object, object, object)

        def __init__(self):
            super().__init__()
            self.plot_signal.connect(self.do_plot)
            self.windows = []

        @QtCore.Slot(object, object, str, object, object, object)
        def do_plot(self, times, values, ptype, rows_data, deltas, stream_units):
            times = np.array(times)
            
            # Handle complex strings
            if len(values) > 0 and isinstance(values[0], str) and ('j' in values[0] or 'i' in values[0] or '(' in values[0] or ',' in values[0]):
                try:
                    def parse_complex(v):
                        v = v.replace('i', 'j').strip('()').replace(' ', '').replace('+-', '-')
                        if ',' in v:
                            parts = v.split(',')
                            return complex(float(parts[0]), float(parts[1]))
                        return complex(v)

                    c_values = np.array([parse_complex(v) for v in values])
                    values = np.abs(c_values)
                    new_rows = []
                    for r in rows_data:
                        c_r = np.array([parse_complex(v) for v in r])
                        new_rows.append(np.abs(c_r))
                    rows_data = new_rows
                    print("Converted complex data to magnitude.")
                except ValueError as e:
                    print(f"Failed to parse complex string: '{values[0]}'")
                    raise e
            elif len(values) > 0 and isinstance(values[0], complex):
                values = np.abs(values)
                new_rows = []
                for r in rows_data:
                    new_rows.append(np.abs(r))
                rows_data = new_rows
                print("Converted complex data to magnitude.")
            elif len(values) > 0 and isinstance(values[0], str):
                try:
                    values = np.array([float(v) for v in values])
                except:
                    pass
            else:
                values = np.array(values)
            
            if ptype in ["scope", "peak"]:
                win = BlockScrubberPlot(f"Plot: {ptype}", ptype, rows_data, times, deltas, stream_units)
                self.windows.append(win)
            else:
                win = pg.GraphicsLayoutWidget(show=True, title=f"Plot: {ptype}")
                win.resize(800, 600)
                self.windows.append(win)
                
                plot = win.addPlot()
                
                if ptype == "strip":
                    plot.plot(times / 1e9, values, pen='y')
                    x_label = stream_units[0] if len(stream_units) > 0 else "Time (s)"
                    y_label = stream_units[1] if len(stream_units) > 1 else "Amplitude"
                    plot.setLabel('bottom', x_label)
                    plot.setLabel('left', y_label)
                        
                elif ptype == "history":
                    curve = plot.plot(pen='y')
                    window_size = 5.0 # 5 seconds
                    x_label = stream_units[0] if len(stream_units) > 0 else "Time (s)"
                    y_label = stream_units[1] if len(stream_units) > 1 else "Amplitude"
                    plot.setLabel('bottom', x_label)
                    plot.setLabel('left', y_label)
                    
                    state = {'idx': 0}
                    def update():
                        if len(times) == 0:
                            return
                        if state['idx'] >= len(times):
                            state['idx'] = 0
                        
                        t_start = times[state['idx']]
                        t_end = t_start + window_size * 1e9
                        
                        end_idx = np.searchsorted(times, t_end)
                        if end_idx <= state['idx']:
                            end_idx = state['idx'] + 1
                            
                        curve.setData(times[state['idx']:end_idx] / 1e9, values[state['idx']:end_idx])
                        plot.setXRange(t_start / 1e9, t_end / 1e9)
                        
                        state['idx'] += max(1, (end_idx - state['idx']) // 10)
                        
                    timer = QtCore.QTimer()
                    timer.timeout.connect(update)
                    timer.start(50)
                    win.timer = timer
except NameError:
    PlotManager = None


class GraphCLI(cmd.Cmd):
    intro = "\nWelcome to the DXDB Graph Interactive CLI.\nType 'help' or '?' to list commands."
    prompt = "(graph) "
    
    def __init__(self, db_path, qapp):
        super().__init__()
        self.qapp = qapp
        self.load_db(db_path)
        
    def load_db(self, db_path):
        self.db_path = db_path
        self.reader = DxdbReader.DxdbReader(db_path)
        if not self.reader.connect():
            print("Failed to connect to SQLite DXDB.")
        
        self.records = self.reader.get_all_records()
        self.record = self.records[-1] if self.records else None
        if self.record:
            self.name_map = self.reader.get_logical_name_map(self.record)
        else:
            self.name_map = {}
        print(f"Loaded DB: {db_path}")



    def do_show(self, arg):
        """show processors | show processor streams"""
        if arg == "processors":
            print("Processors:")
            if self.record and self.record.graphJson:
                for idx, ds in enumerate(self.record.graphJson.get("datasources", [])):
                    print(f"  [{idx}] {ds.get('name')} ({ds.get('type')})")
            else:
                print("  No graph JSON found in DB. You can still plot using integer indexes if you know them.")
        elif arg == "processor streams":
            print("Streams:")
            sources = {}
            for (src_idx, strm_idx), (src_name, strm_name) in self.name_map.items():
                if src_idx not in sources:
                    sources[src_idx] = {"name": src_name, "streams": []}
                sources[src_idx]["streams"].append((strm_idx, strm_name))
            
            for src_idx, src_data in sources.items():
                print(f"Processor {src_idx} ('{src_data['name']}'):")
                for strm_idx, strm_name in src_data["streams"]:
                    print(f"  Stream {strm_idx}: {strm_name}")
        else:
            print("Unknown show command. Try 'show processors' or 'show processor streams'")
            
    def do_plot(self, arg):
        """plot <source_idx> <stream_idx> <time_start> <time_end> <plot_type>
        
        plot_type can be: strip, scope, history
        time_start and time_end are in nanoseconds, or use '0' to mean 'all'.
        
        Example:
          plot 0 1 0 0 strip
          plot 1 0 1000000 2000000 history
        """
        args = arg.split()
        if len(args) < 5:
            print("Usage: plot <source_idx> <stream_idx> <time_start> <time_end> <plot_type>")
            return
            
        try:
            src_idx = int(args[0])
            strm_idx = int(args[1])
            t_start = int(args[2]) if args[2] != '0' else None
            t_end = int(args[3]) if args[3] != '0' else None
            ptype = args[4].lower()
        except ValueError:
            print("Error: Indexes and times must be integers.")
            return
            
        print(f"Querying data for Source {src_idx}, Stream {strm_idx}...")
        
        times = []
        values = []
        rows_data = []
        deltas = []
        record_id = self.record.ds_id if self.record else 1
        
        for data_row in self.reader.stream_data_rows(record_id, t_start, t_end):
            if data_row.source_index == src_idx and data_row.stream_index == strm_idx:
                samples = self.reader.parse_data_samples(data_row)
                row_vals = []
                for s in samples:
                    times.append(s.timestamp)
                    values.append(s.value)
                    row_vals.append(s.value)
                if row_vals:
                    rows_data.append(row_vals)
                    deltas.append(data_row.delta)
                    
        if not times:
            print("No data found for the given range.")
            return
            
        stream_units = []
        if self.record and self.record.graphJson:
            datasources = self.record.graphJson.get("datasources", [])
            if src_idx < len(datasources):
                ds = datasources[src_idx]
                streams = ds.get("settings", {}).get("streams", [])
                if strm_idx < len(streams):
                    s = streams[strm_idx]
                    stream_units = s.get("units", [])

        print(f"Loaded {len(times)} samples. Spawning plot...")
        
        global _plot_manager
        if _plot_manager:
            _plot_manager.plot_signal.emit(times, values, ptype, rows_data, deltas, stream_units)

    def do_quit(self, arg):
        """Exit the CLI."""
        print("Exiting...")
        self.reader.disconnect()
        import os
        os._exit(0)
        return True
    
    def do_EOF(self, line):
        return self.do_quit(line)


def cli_thread_func(db_path, qapp):
    time.sleep(0.5) # Give UI thread a moment to start
    cli = GraphCLI(db_path, qapp)
    try:
        cli.cmdloop()
    except KeyboardInterrupt:
        print("\nExiting...")
        cli.reader.disconnect()
        import os
        os._exit(0)

_plot_manager = None

class BuildCLI(cmd.Cmd):
    prompt = "(build) "
    intro = "Entered interactive graph builder.\nCommands: add, remove, edit, print, run, cancel"
    
    def __init__(self, input_file):
        super().__init__()
        self.input_file = input_file
        self.db_path = None
        self.graph = {
            "version": "1.0",
            "name": "InteractiveGraph",
            "datasources": []
        }
        
        # Add Reader
        ext = os.path.splitext(input_file)[1].lower()
        if ext.startswith(".datx"):
            comp_type = "8f3b2c1d-4e5a-4b6c-7d8e-9f0a1b2c3d4e"
            comp_name = "DATXReader"
        else:
            comp_type = "36ccabd4-4c34-427e-950e-c3735bc0e5eb"
            comp_name = "RWXReader"
            
        self.graph["datasources"].append({
            "enabled": True,
            "name": comp_name,
            "logicalName": f"{comp_name}-Reader",
            "type": comp_type,
            "settings": {
                "filename": input_file,
                "output_rate": 10
            }
        })
        print(f"Initialized graph with {comp_name} pointing to {input_file}")

    def update_graph_streams(self):
        try:
            lib_mgr = phoenixpy.componentLibrary.getComponentLibraryManager()
            for component_dir in phoenixpy.default_component_dirs:
                lib_mgr.addPath(component_dir.encode('utf-8'))
                
            manager = phoenixpy.componentManager.ComponentManager(b"GraphCLI_Temp")
            gj = phoenixpy.phoenixJson.getJson(json.dumps(self.graph).encode('utf-8'))
            manager.parseGraph(gj)
            manager.setup()
            
            out_gj = manager.getGraph()
            nj = phoenixpy.graphJson.GraphToJson(out_gj)
            updated_graph_str = phoenixpy.phoenixJson.getJsonString(nj).decode('utf-8')
            updated_graph = json.loads(updated_graph_str)

            # Merge streams back into self.graph
            for orig_ds in self.graph["datasources"]:
                new_ds = next((ds for ds in updated_graph["datasources"] if ds["name"] == orig_ds["name"]), None)
                if new_ds and "streams" in new_ds.get("settings", {}):
                    orig_ds["settings"]["streams"] = new_ds["settings"]["streams"]

            return True
        except Exception as e:
            print(f"Failed to update graph streams: {e}")
            return False

    def get_source_streams(self, source_name):
        self.update_graph_streams()
        src_node = next((ds for ds in self.graph["datasources"] if ds["name"] == source_name), None)
        if not src_node:
            return []
        return src_node.get("settings", {}).get("streams", [])

    def do_validate(self, arg):
        self.update_graph_streams()
        return True

    def _get_schema(self, attr_file):
        import phoenixpy
        import os, json
        if not attr_file: return None
        for comp_dir in phoenixpy.default_component_dirs:
            schema_path = os.path.join(comp_dir, 'schemas', attr_file)
            if os.path.exists(schema_path):
                try:
                    with open(schema_path, 'r') as f:
                        return json.load(f)
                except:
                    pass
        return None

    def _prompt_properties(self, properties, prefix=''):
        res = {}
        if not properties: return res
        print(f"\n--- {prefix} Settings ---")
        for prop_name, prop_def in properties.items():
            if prop_name.startswith('$'): continue
            title = prop_def.get('title', prop_name)
            default = prop_def.get('default', '')
            ptype = prop_def.get('type', 'string')
            prompt_str = f"  {title}"
            if default != '': prompt_str += f" [{default}]"
            prompt_str += ": "
            
            while True:
                val = input(prompt_str).strip()
                if not val and default != '':
                    val = default
                if not val and default == '':
                    break
                try:
                    if ptype == 'integer': res[prop_name] = int(val)
                    elif ptype == 'number': res[prop_name] = float(val)
                    elif ptype == 'boolean': res[prop_name] = str(val).lower() in ['true', '1', 'y', 'yes']
                    else: res[prop_name] = str(val)
                    break
                except ValueError:
                    print(f"  Invalid input, expected {ptype}")
        return res

    def do_add(self, arg):
        """Interactive wizard to add a component."""
        import json
        ctype = input("Add component Name/Type (e.g. FFT, Peak, Tach): ").strip().lower()
        if ctype == 'fft':
            ctype = 'fdft'  # map fft to FDFT
            
        import phoenixpy
        lib_mgr = phoenixpy.componentLibrary.getComponentLibraryManager()
        adapters = lib_mgr.getAdapters()
        comp_info = None
        
        # 1st pass: exact match
        for a in adapters:
            info = json.loads(a.getInfo().getJsonString().decode('utf-8'))
            if info.get('name', '').lower() == ctype:
                comp_info = info
                break
                
        # 2nd pass: substring match
        if not comp_info:
            for a in adapters:
                info = json.loads(a.getInfo().getJsonString().decode('utf-8'))
                if ctype in info.get('name', '').lower():
                    comp_info = info
                    break
                    
        if not comp_info:
            print(f"Component '{ctype}' not found.")
            return
            
        uuid = comp_info.get('uuid')
        print(f"Found component: {comp_info.get('name')} ({uuid})")
        
        schema = self._get_schema(comp_info.get('attributes'))
        comp_settings = {}
        stream_settings = {}
        if schema and "definitions" in schema:
            comp_props = schema["definitions"].get("component_settings", {}).get("properties", {})
            if comp_props:
                comp_settings = self._prompt_properties(comp_props, "Component")
            
            # As per requirement: "For the component_streams_settings defined in the schema, 
            # apply the same setting entered for all streams after the _import is performed."
            stream_props = schema["definitions"].get("component_stream_settings", {}).get("properties", {})
            if not stream_props and "component_streams_settings" in schema["definitions"]:
                stream_props = schema["definitions"]["component_streams_settings"].get("properties", {})
                
            if stream_props:
                stream_settings = self._prompt_properties(stream_props, "Stream")

        name = input("Logical Name: ").strip()
        
        # Display available parents
        print("\nAvailable parent components:")
        for idx, ds in enumerate(self.graph["datasources"]):
            print(f"  {idx}: {ds['name']}")
            
        parent_idx = input("Select parent index: ").strip()
        try:
            parent_idx = int(parent_idx)
            parent_name = self.graph["datasources"][parent_idx]["name"]
        except:
            print("Invalid index.")
            return

        enable_all = input("Enable all streams from parent? (y/n): ").strip().lower() == 'y'
        
        node = {
            "enabled": True,
            "name": name,
            "logicalName": name,
            "type": uuid,
            "settings": comp_settings
        }
        
        streams = self.get_source_streams(parent_name)
        if not streams:
            print("No streams found from parent.")
            return
            
        node["settings"]["streams"] = []
        
        if enable_all:
            for s in streams:
                new_s = dict(s)
                new_s["sources"] = [{"sourcename": str(parent_name), "streamname": str(s.get("name", ""))}]
                new_s["mode"] = 0
                new_s.update(stream_settings)
                node["settings"]["streams"].append(new_s)
            self.graph["datasources"].append(node)
            print(f"Added {name} connected to {parent_name} (All streams)")
        else:
            print("Available streams:")
            for i, s in enumerate(streams):
                print(f"  {i}: {s.get('name', 'Unknown')}")
            choices = input("Select stream indices to process (comma separated): ").strip().split(',')
            for c in choices:
                try:
                    sidx = int(c.strip())
                    new_s = dict(streams[sidx])
                    new_s["sources"] = [{"sourcename": str(parent_name), "streamname": str(new_s.get("name", ""))}]
                    new_s["mode"] = 0
                    new_s.update(stream_settings)
                    node["settings"]["streams"].append(new_s)
                except:
                    print(f"Invalid index: {c}")
            self.graph["datasources"].append(node)
            print(f"Added {name} with selected streams.")

    def do_print(self, arg):
        """Print the graph component level connections."""
        print("\nGraph Connections:")
        for ds in self.graph["datasources"]:
            parents = []
            if 'settings' in ds and 'autostreams' in ds['settings']:
                parents.extend([p['sourcename'] for p in ds['settings']['autostreams']])
            if 'settings' in ds and 'streams' in ds['settings']:
                for strm in ds['settings']['streams']:
                    if 'sources' in strm:
                        parents.extend([p['sourcename'] for p in strm['sources']])
            
            parent_str = ", ".join(set(parents)) if parents else "None"
            print(f"  {ds['name']} ({ds['type']})")
            print(f"    <- Inputs from: {parent_str}")
        print()
            
    def do_remove(self, arg):
        """remove <logical_name>"""
        name = arg.strip()
        self.graph["datasources"] = [ds for ds in self.graph["datasources"] if ds["name"] != name]
        print(f"Removed {name}")

    def do_edit(self, arg):
        """edit <logical_name>"""
        name = arg.strip()
        ds = next((d for d in self.graph["datasources"] if d["name"] == name), None)
        if not ds:
            print(f"Component {name} not found.")
            return
            
        print(f"Editing settings for {name}:")
        for k, v in ds["settings"].items():
            if k in ['autostreams', 'streams', 'filename']: continue
            new_val = input(f"  {k} [{v}]: ").strip()
            if new_val:
                try:
                    ds["settings"][k] = type(v)(new_val)
                except:
                    ds["settings"][k] = new_val
        print("Updated.")

    def do_run(self, arg):
        """Run the built graph."""
        print("do_run was called!", flush=True)
        import tempfile, time, os
        
        # MUST update streams to get actual output stream names from processors!
        print("Updating graph streams before running...", flush=True)
        self.update_graph_streams()
        
        self.db_path = os.path.join(tempfile.gettempdir(), f"graph_out_{int(time.time())}.dxdb")
        writer_node = {
            "enabled": True,
            "name": "SQLiteWriter",
            "type": "61ca313f-6b13-4d44-9956-237185cfd1e4",
            "settings": {
                "storename": self.db_path,
                "streams": []
            }
        }
        
        # Collect explicit streams from all existing datasources
        for ds in self.graph["datasources"]:
            if ds["name"] != "SQLiteWriter":
                streams = self.get_source_streams(ds["name"])
                for s in streams:
                    s = dict(s)
                    s["sources"] = [{"sourcename": str(ds["name"]), "streamname": str(s.get("name", ""))}]
                    s["mode"] = 0
                    writer_node["settings"]["streams"].append(s)
                    
        self.graph["datasources"].append(writer_node)
        
        print(f"Running graph... Writing {len(writer_node['settings']['streams'])} streams to SQLite DB. Please wait.", flush=True)
        licenser = get_licenser()
        print("Licenser ready.", flush=True)
        run_graph(self.graph)
        if licenser and licenser.isConnected():
            licenser.disconnect()
        
        print(f"Graph execution finished. DB saved to {self.db_path}")
        return True
        
    def do_save(self, arg):
        """Save the built graph to a JSON file. Usage: save <filename>"""
        import json
        filename = arg.strip()
        if not filename:
            print("Please provide a filename. Usage: save <filename>")
            return
            
        try:
            with open(filename, 'w') as f:
                json.dump(self.graph, f, indent=4)
            print(f"Successfully saved graph to {filename}")
        except Exception as e:
            print(f"Error saving graph: {e}")

    def do_cancel(self, arg):
        """Cancel build mode."""
        sys.exit(0)


def main():
    parser = argparse.ArgumentParser(description="Process graph and run interactive DXDB CLI.")
    parser.add_argument("--build", help="Path to input file (RWX or DATX) to launch interactive builder.")
    parser.add_argument("--graph", help="Path to JSON graph file to execute directly.")
    parser.add_argument("--db", help="Path to existing DXDB file to load directly.")
    args = parser.parse_args()

    db_path = None
    
    licenser = get_licenser()
    if not licenser or not licenser.isConnected():
        print("Warning: Could not connect to Phoenix licenser.")
    
    if args.build:
        if not os.path.exists(args.build):
            print(f"Error: Input file {args.build} does not exist.")
            sys.exit(1)
        cli = BuildCLI(args.build)
        cli.cmdloop()
        db_path = cli.db_path
        if not db_path or not os.path.exists(db_path):
            print("Graph building cancelled or failed.")
            sys.exit(1)
            
    elif args.graph:
        if not os.path.exists(args.graph):
            print(f"Error: Graph file {args.graph} does not exist.")
            sys.exit(1)
        with open(args.graph, 'r') as f:
            graph_data = json.load(f)
            
        import tempfile, time
        db_path = os.path.join(tempfile.gettempdir(), f"graph_out_{int(time.time())}.dxdb")
        
        # Ensure SQLite writer is present
        has_sqlite = False
        for ds in graph_data.get("datasources", []):
            if ds.get("type") in ["61ca313f-6b13-4d44-9956-237185cfd1e4", "SQLiteStoreOfflineOutput", "SQLiteStoreOutput"]:
                has_sqlite = True
                
        if False:
            writer_node = {
                "enabled": True,
                "name": "SQLiteWriter",
                "type": "61ca313f-6b13-4d44-9956-237185cfd1e4",
                "settings": {
                    "storename": db_path,
                    "autostreams": []
                }
            }
            for ds in graph_data.get("datasources", []):
                writer_node["settings"]["autostreams"].append({"sourcename": ds["name"]})
            graph_data.setdefault("datasources", []).append(writer_node)
            
        print("Running graph...")
        licenser = get_licenser()
        run_graph(graph_data)
        if licenser and licenser.isConnected():
            licenser.disconnect()
            
    elif args.db:
        if not os.path.exists(args.db):
            print(f"Error: Database {args.db} does not exist.")
            sys.exit(1)
        db_path = args.db
        
    else:
        parser.print_help()
        sys.exit(1)

    print(f"\nLoading database for interactive plotting: {db_path}")

    # Launch Interactive CLI
    app = QtWidgets.QApplication(sys.argv)
    
    global _plot_manager
    _plot_manager = PlotManager()
    
    cli_thread = threading.Thread(target=cli_thread_func, args=(db_path, app))
    cli_thread.daemon = True
    cli_thread.start()
    
    if hasattr(app, 'exec'):
        sys.exit(app.exec())
    else:
        sys.exit(app.exec_())

if __name__ == "__main__":
    main()
