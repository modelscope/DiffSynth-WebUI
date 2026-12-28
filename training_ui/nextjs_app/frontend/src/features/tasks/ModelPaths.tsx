import { Button, Field } from "@/components/ui";

export type ModelPath = { model_id: string; file_pattern: string; local_path: string; fp8: boolean; nf4: boolean; exclude_modules: string };

type Props = {
  modelPaths: ModelPath[];
  setModelPaths: (paths: ModelPath[]) => void;
};

export function ModelPaths({ modelPaths, setModelPaths }: Props) {
  function updateRow(index: number, patch: Partial<ModelPath>) {
    if (patch.fp8) patch.nf4 = false;
    if (patch.nf4) patch.fp8 = false;
    setModelPaths(modelPaths.map((row, i) => i === index ? { ...row, ...patch } : row));
  }

  return (
    <Field
      label="Model Paths"
    >
      <div className="overflow-x-auto rounded-lg border border-slate-800">
        <table className="min-w-[820px]">
          <thead>
            <tr>
              <th>model_id</th>
              <th>file_pattern</th>
              <th>local_path</th>
              <th className="w-12 text-center">FP8</th>
              <th className="w-12 text-center">NF4</th>
              <th>exclude_modules</th>
              <th className="w-10"></th>
            </tr>
          </thead>
          <tbody>
            {modelPaths.map((mp, idx) => (
              <tr key={idx}>
                {(["model_id", "file_pattern", "local_path"] as const).map((key) => (
                  <td key={key}>
                    <input className="w-full" value={mp[key]}
                      onChange={(e) => updateRow(idx, { [key]: e.target.value })} />
                  </td>
                ))}
                {(["fp8", "nf4"] as const).map((key) => (
                  <td key={key} className="text-center">
                    <input type="checkbox" checked={mp[key]}
                      onChange={(e) => updateRow(idx, { [key]: e.target.checked })} />
                  </td>
                ))}
                <td>
                  <input className="w-full" value={mp.exclude_modules} disabled={!mp.nf4}
                    onChange={(e) => updateRow(idx, { exclude_modules: e.target.value })} />
                </td>
                <td>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setModelPaths(modelPaths.filter((_, i) => i !== idx))}
                  >
                    ×
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-2">
        <Button
          variant="outline"
          size="sm"
          onClick={() =>
            setModelPaths([
              ...modelPaths,
              { model_id: "", file_pattern: "", local_path: "", fp8: false, nf4: false, exclude_modules: "" },
            ])
          }
        >
          + Add Row
        </Button>
      </div>
    </Field>
  );
}
