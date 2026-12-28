import { Card, Field } from "@/components/ui";

export type StageParameters = {
  max_timestep_boundary?: number;
  min_timestep_boundary?: number;
};

type Props = {
  stageParameters: StageParameters[];
  setStageParameters: (stages: StageParameters[]) => void;
};

export function TrainingParameters({ stageParameters, setStageParameters }: Props) {
  if (!stageParameters.some((stage) => Object.keys(stage).length > 0)) return null;
  return (
    <Card title="Multi-stage Training Parameters">
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {stageParameters.map((stage, index) => {
          if (Object.keys(stage).length === 0) return null;
          return (
            <div key={index} className="border-l-2 border-slate-700 pl-4">
              <div className="mb-3 text-sm font-medium text-slate-200">
                Stage {index + 1}
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {(["min_timestep_boundary", "max_timestep_boundary"] as const).map((key) =>
                  stage[key] !== undefined && (
                    <Field key={key} label={key}>
                      <input
                        type="number" min={0} max={1} step="any" className="w-full"
                        value={stage[key]}
                        onChange={(event) => {
                          const value = Number(event.target.value);
                          setStageParameters(stageParameters.map((item, i) =>
                            i === index ? { ...item, [key]: value } : item,
                          ));
                        }}
                      />
                    </Field>
                  ),
                )}
              </div>
            </div>
          );
        })}
      </div>
    </Card>
  );
}
