from pydantic import BaseModel


class MaterialFieldOut(BaseModel):
    label: str
    placeholder: str
    hint: str = ""


class SceneMaterialsOut(BaseModel):
    target: MaterialFieldOut
    position: MaterialFieldOut
    spec: MaterialFieldOut
    profile: MaterialFieldOut


class SceneReportLabelsOut(BaseModel):
    target: str
    position: str


class SceneOptionOut(BaseModel):
    key: str
    label: str
    short: str
    tagline: str
    candidate_noun: str
    rounds: list[str]
    round_labels: dict[str, str]
    round_avatars: dict[str, str]
    round_role_names: dict[str, str]
    dimensions: dict[str, list[str]]
    materials: SceneMaterialsOut
    report_labels: SceneReportLabelsOut


class ScenesResponse(BaseModel):
    scenes: list[SceneOptionOut]
