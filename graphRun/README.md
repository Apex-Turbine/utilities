# DXDB Graph Interactive CLI

This utility provides an interactive command-line interface for constructing, editing, and executing signal processing pipelines using the `phoenixpy` component library. 

## Features
- **Interactive Graph Builder**: Interactively add, configure, and remove data sources and processing nodes (like FFT, Peak, Tach, DATX/RWX readers).
- **Stream Auto-Routing**: Automatically connects the data output streams from source readers directly to analytical nodes or the final SQLite writer block.
- **Immediate Execution**: Immediately compiles your pipeline into a Phoenix graph JSON representation, provisions the internal streams, runs the data flow, and dumps the output into a `.dxdb` (SQLite) database.
- **Plotting Integration**: Once execution completes, it drops you into an interactive viewer/plotter shell utilizing the generated `.dxdb` database context.

## Usage

You can launch the CLI with an initial reader file (like `.datx`, `.datx_index`, or `.rwx`):

```bash
python cli.py --build <path_to_data_file>
```

Or you can specify an existing saved graph config to load from:

```bash
python cli.py --graph <path_to_graph_json>
```

### Interactive Commands
Inside the `(build)` prompt, the following commands are available:
- `add` - Add a new processing component to the graph. The CLI will prompt you for the node type (e.g., FFT, Peak), its settings, and its parent connection.
- `edit` - Edit the settings of an existing component in the graph.
- `remove` - Remove a component from the graph.
- `print` - Print the current JSON structure of the pipeline.
- `run` - Finalizes the graph, hooks up the `SQLiteWriter`, processes the data using the C++ backend engines, and exports the `.dxdb` file.
- `cancel` - Exit without executing.

## Notes
Make sure your Python environment contains the compiled `phoenixpy` library and its corresponding `bin/components/` DLLs (like `DataStores.dll`). The pipeline heavily relies on these binaries for parsing massive telemetry datasets and routing them efficiently.
