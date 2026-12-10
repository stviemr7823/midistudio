from dataclasses import dataclass
from .models import SourceEvidence
from .stage_models import PresenceEvidence, RecurrenceEvidence, ConsolidationEvidence
from .source import analyze_source
from .presence import analyze_presence
from .recurrence import analyze_recurrence
from .consolidation import analyze_consolidation
from .texture import TextureEvidence, analyze_texture
from .refinement import RefinementEvidence, analyze_refinement
from .union import UnionEvidence, analyze_union
from .transfer import TransferEvidence, analyze_transfer

@dataclass(frozen=True)
class MelodicEvidence:
    source: SourceEvidence
    presence: PresenceEvidence
    recurrence: RecurrenceEvidence
    consolidation: ConsolidationEvidence
    texture: TextureEvidence
    refinement: RefinementEvidence
    union: UnionEvidence
    final: TransferEvidence

def analyze_melodic(data: bytes, *, expected_sha256=None, allow_reference_correction=False) -> MelodicEvidence:
    s=analyze_source(data,expected_sha256=expected_sha256,allow_reference_correction=allow_reference_correction)
    p=analyze_presence(s); r=analyze_recurrence(s,p); c=analyze_consolidation(s,p,r)
    t=analyze_texture(s,c); f=analyze_refinement(s,c,t)
    u=analyze_union(s,c,f); v=analyze_transfer(r,c,u)
    return MelodicEvidence(s,p,r,c,t,f,u,v)
