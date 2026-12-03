"""Dependency-free validation of the version 1 descriptive reference format."""
import json
import re
import sys
from pathlib import Path
from collections import Counter

CATEGORIES = {'form','dance','jazz_blues','popular','texture','device'}
SCOPES = {'composition','section','passage'}
TEXT = {'id','name','description','category'}
LISTS = {'scope','defining_characteristics','typical_characteristics','distinguishing_evidence','recognized_variations','interpretive_cautions','related_profiles'}

def validate(data):
    def require(condition, message):
        if not condition:
            raise ValueError(message)
    require(isinstance(data, dict), 'Library must be an object')
    require(set(data)=={'schema_version','library_version','description','profiles'}, 'Invalid library fields')
    require(type(data['schema_version']) is int and data['schema_version']==1, 'Unsupported schema version')
    require(isinstance(data['library_version'],str) and re.fullmatch(r'\d+\.\d+\.\d+',data['library_version']), 'Invalid library version')
    require(isinstance(data['description'],str) and data['description'].strip(), 'Missing library description')
    require(isinstance(data['profiles'],list) and data['profiles'], 'Empty or invalid profile collection')
    ids=set()
    for i, profile in enumerate(data['profiles']):
        require(isinstance(profile,dict) and set(profile)==TEXT|LISTS, f'Invalid fields at profile {i}')
        for key in TEXT:
            require(isinstance(profile[key],str) and profile[key].strip(), f'Invalid {key} at profile {i}')
        ident=profile['id']
        require(re.fullmatch(r'[a-z][a-z0-9_]*',ident), f'Invalid ID: {ident}')
        require(ident not in ids, f'Duplicate ID: {ident}')
        ids.add(ident)
        require(profile['category'] in CATEGORIES, f'Invalid category: {ident}')
        for key in LISTS:
            value=profile[key]
            require(isinstance(value,list) and (value or key=='related_profiles'), f'Invalid list {ident}.{key}')
            require(all(isinstance(x,str) and x.strip() for x in value), f'Invalid list entry {ident}.{key}')
            require(len(value)==len(set(value)), f'Duplicate list entry {ident}.{key}')
        require(set(profile['scope'])<=SCOPES, f'Invalid scope: {ident}')
    for profile in data['profiles']:
        require(set(profile['related_profiles'])<=ids-{profile['id']}, f'Invalid related profile: {profile["id"]}')
    return Counter(x['category'] for x in data['profiles'])

# Shared reference loader and evidence contract. No classification rules.
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Mapping
import hashlib

DEFAULT_LIBRARY = Path(__file__).resolve().parent.parent / 'data' / 'musical_profiles.json'

class EvidenceState(str, Enum):
    SUPPORTED = 'supported'
    CONTRADICTED = 'contradicted'
    INCONCLUSIVE = 'inconclusive'
    UNAVAILABLE = 'unavailable'

@dataclass(frozen=True)
class EvidenceObservation:
    evidence_id: str
    state: EvidenceState
    scope: str
    detail: str
    source_refs: tuple[str, ...] = ()
    start_bar: int | None = None
    end_bar: int | None = None

    def __post_init__(self):
        if not isinstance(self.evidence_id, str) or not re.fullmatch(r'[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+', self.evidence_id):
            raise ValueError('Invalid evidence identifier')
        if not isinstance(self.state, EvidenceState) or self.scope not in SCOPES:
            raise ValueError('Invalid evidence state or scope')
        if not isinstance(self.detail, str) or not self.detail.strip():
            raise ValueError('Missing evidence detail')
        if not isinstance(self.source_refs, tuple) or any(not isinstance(x,str) or not x.strip() for x in self.source_refs):
            raise ValueError('Invalid source references')
        if self.state in (EvidenceState.SUPPORTED, EvidenceState.CONTRADICTED) and not self.source_refs:
            raise ValueError('Qualified evidence requires source references')
        if (self.start_bar is None) != (self.end_bar is None):
            raise ValueError('Both bounds required')
        if self.start_bar is not None and (type(self.start_bar) is not int or type(self.end_bar) is not int or not 1 <= self.start_bar <= self.end_bar):
            raise ValueError('Invalid inclusive measure bounds')
        if self.scope != 'composition' and self.start_bar is None:
            raise ValueError('Local evidence requires measure bounds')

@dataclass(frozen=True)
class ReferenceLibrary:
    version: str
    sha256: str
    profiles: Mapping[str, Mapping]

    def get(self, profile_id: str):
        return self.profiles.get(profile_id)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'Duplicate JSON key: {key}')
        result[key] = value
    return result


def load_reference_library(path=DEFAULT_LIBRARY):
    raw = Path(path).read_bytes()
    data = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object)
    validate(data)
    profiles = {p['id']: MappingProxyType({k: tuple(v) if isinstance(v,list) else v for k,v in p.items()}) for p in data['profiles']}
    return ReferenceLibrary(data['library_version'], hashlib.sha256(raw).hexdigest(), MappingProxyType(profiles))
