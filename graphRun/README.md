# DXDB Graph Interactive CLI

> **⚠️ DISCLAIMER**
> This is a sample/example application provided for demonstration and educational purposes. It is not intended for production use and may contain errors or untested edge cases. Use at your own risk.

This utility provides an interactive command-line interface for constructing, editing, executing, and visualizing signal processing pipelines using the `phoenixpy` component library. 

## Features
- **Interactive Graph Builder**: Interactively add, configure, and remove data sources and processing nodes (like FFT, Peak, Tach, DATX/RWX readers).
- **Stream Auto-Routing**: Automatically connects the data output streams from source readers directly to analytical nodes or the final SQLite writer block.
- **Immediate Execution**: Immediately compiles your pipeline into a Phoenix graph JSON representation, provisions the internal streams, runs the data flow, and dumps the output into a `.dxdb` (SQLite) database.
- **Interactive Plotting Shell**: Once execution completes, or when opening a database directly, the CLI drops you into an interactive viewer/plotter shell utilizing the generated `.dxdb` database context, where you can query and visualize the processed streams.

## Launch Modes

You can launch the CLI in three primary modes depending on your workflow:

### 1. Interactive Builder Mode
Launch with an initial reader file (like `.datx`, `.datx_index`, or `.rwx`):
```bash
python cli.py --build <path_to_data_file>
```
This drops you into the `(build)` prompt to assemble the pipeline before running.

### 2. Direct Graph Execution Mode
Specify an existing saved graph config to load from and run automatically:
```bash
python cli.py --graph <path_to_graph_json>
```

### 3. Direct Plotting / Database Mode
Open an already-processed DXDB SQLite database directly for plotting and analysis without running a graph:
```bash
python cli.py --db <path_to_existing.dxdb>
```
This drops you immediately into the `(graph)` prompt.

---

## Interactive Builder Commands
Inside the `(build)` prompt (launched via `--build`), the following commands are available:
- `add` - Add a new processing component to the graph. The CLI will prompt you for the node type (e.g., FFT, Peak), its settings, and its parent connection.
- `edit` - Edit the settings of an existing component in the graph.
- `remove` - Remove a component from the graph.
- `print` - Print the current JSON structure and connections of the pipeline.
- `save <filename>` - Save the current graph configuration to a JSON file.
- `run` - Finalizes the graph, hooks up the `SQLiteWriter`, processes the data using the C++ backend engines, and exports the `.dxdb` file. Upon completion, it automatically transitions into the plotting CLI.
- `cancel` - Exit without executing.

---

## Interactive Plotting Commands
Inside the `(graph)` prompt (launched after `run` or via `--db`), the following commands are available for data visualization:

- `show processors` - Lists all processing components (sources/nodes) that were saved into the database, along with their source indices.
- `show processor streams` - Lists all data streams emitted by each processor, along with their stream indices.

- `plot <source_idx> <stream_idx> <time_start> <time_end> <plot_type>`
  Extracts and visualizes a specific stream from the database.
  - **`time_start` / `time_end`**: Specified in nanoseconds. Use `0` for both to plot all available data.
  - **`plot_type`**: Can be one of:
    - `strip`: Standard 2D strip chart plotting amplitude over time.
    - `scope`: Real-time style oscilloscope visualization for block data (ideal for FFT blocks).
    - `history`: A rolling time-window playback plot of the signal.
  
  **Examples:**
  ```bash
  plot 0 1 0 0 strip
  plot 1 0 1000000 2000000 history
  plot 2 0 0 0 scope
  ```

- `quit` - Exit the application.

## Notes
Make sure your Python environment contains the compiled `phoenixpy` library and its corresponding `bin/components/` DLLs (like `DataStores.dll`). The pipeline heavily relies on these binaries for parsing massive telemetry datasets and routing them efficiently.
