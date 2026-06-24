import json
import os
import uuid

def _get_schema(lib_mgr, attr_file):
    import phoenixpy
    if not attr_file: return None
    for comp_dir in phoenixpy.default_component_dirs:
        schema_path = os.path.join(comp_dir, 'schemas', attr_file)
        if os.path.exists(schema_path):
            with open(schema_path, 'r') as f:
                return json.load(f)
    return None

def _prompt_properties(properties, prefix=''):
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

