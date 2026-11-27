"""Fachobjekte; Szenarien bleiben getrennt von Rohdaten und Historie."""
from dataclasses import dataclass,field
from datetime import datetime,timezone
from pathlib import Path
import json
import math
from functools import cached_property,lru_cache
from restaurant_planning.pipeline import ROOT
from restaurant_planning.models.time import utc_candidates


def load_policy(path=None):
    policy=json.loads(Path(path or ROOT/'config/planning.json').read_text(encoding='utf-8'))
    return validate_policy(policy)


def validate_policy(policy):
    if policy['coverage_step_minutes']!=15: raise ValueError('Diese Version prüft auf dem 15-Minuten-Raster')
    for key in ['adult_daily_minutes','adult_weekly_minutes','adult_rest_minutes','minor_daily_minutes','minor_weekly_minutes','minor_rest_minutes','solver_seconds']:
        if policy[key]<=0: raise ValueError(f'Ungültiger Parameter {key}')
    if policy['adult_daily_minutes']>480 or policy['minor_daily_minutes']>480:
        raise ValueError('Erweiterungen über das geprüfte 8h-Standardprofil benötigen ein neues Regelprofil')
    if policy['adult_rest_minutes']<660 or policy['minor_rest_minutes']<720:
        raise ValueError('Verkürzte Ruhezeiten sind in diesem Profil nicht implementiert')
    if not policy['role_requirements'] or any(type(n) is not int or n<0 for n in policy['role_requirements'].values()):
        raise ValueError('Ungültige Rollenbesetzung')
    if policy['minimum_staff']<sum(policy['role_requirements'].values()):
        raise ValueError('Mindestbesetzung muss mindestens Summe der exklusiven Rollen sein')
    if policy['start_step_minutes'] not in (15,30,60): raise ValueError('Start-Raster muss 15, 30 oder 60 Minuten sein')
    if not policy['shift_net_minutes'] or any(not isinstance(n,int) or n<=0 or n>480 or n%15 for n in policy['shift_net_minutes']):
        raise ValueError('Ungültige Schichtvorlage')
    if policy['qualification_min_level']<2: raise ValueError('Unter-Anleitung-Einsätze benötigen ein eigenes Betreuungsmodell')
    if policy['adult_max_continuous_minutes']>360 or policy['minor_max_continuous_minutes']>270: raise ValueError('Kontinuierliche Arbeitszeit überschreitet geprüftes Profil')
    if policy['adult_break_threshold_minutes']>360 or policy['adult_break_minutes']<30 or policy['minor_break_threshold_minutes']>270 or policy['minor_short_break_minutes']<30 or policy['minor_long_break_minutes']<60:
        raise ValueError('Pausenprofil unterschreitet geprüfte Standards')
    if policy['minor_earliest_hour']<6 or policy['minor_latest_hour']>20: raise ValueError('Jugendschutz-Ausnahmen sind nicht freigegeben')
    if type(policy['minimum_start_gap_minutes']) is not int or policy['minimum_start_gap_minutes']<0:
        raise ValueError('Ungültiger Startabstand')
    if policy['minimum_start_gap_minutes']<1440 and policy.get('strategy')!='c10_v1':
        raise ValueError('Reduzierter Startabstand benötigt das getrennte C10-Regelprofil')
    if any(not isinstance(value,(int,float)) or not math.isfinite(value) or value<0 for value in policy['weights'].values()): raise ValueError('Ungültige Zielgewichte')
    if not math.isfinite(policy['orders_per_employee_hour']) or policy['orders_per_employee_hour']<=0: raise ValueError('Ungültige Kapazität')
    return policy


@lru_cache(maxsize=32768)
def utc_minute(local):
    # Pure Berlin-time conversion. Ambiguous/nonexistent times still raise;
    # exceptions are never cached. No employee or policy state enters this cache.
    candidates=utc_candidates(local)
    if len(candidates)!=1: raise ValueError(f'Ungeklärte lokale Zeitumstellung: {local}')
    return int(next(iter(candidates)).timestamp()//60)


@dataclass
class Employee:
    id: str
    attributes: dict
    details: dict=field(default_factory=dict)

    @property
    def home(self): return self.attributes['stammfiliale_id']
    @property
    def wage_cents(self):
        value=float(self.attributes['bruttostundenlohn_eur'])
        if not math.isfinite(value) or value<=0: raise ValueError(f'{self.id}: kein gültiger Bruttostundenlohn')
        return round(value*100)
    @property
    def target(self): return round(float(self.attributes['vertragsstunden_woche'])*60)
    def minor(self,day):
        birth=datetime.fromisoformat(self.attributes['geburtsdatum']).date()
        return day.year-birth.year-((day.month,day.day)<(birth.month,birth.day))<18


@dataclass(frozen=True)
class Shift:
    key: str
    branch: str
    start: datetime
    end: datetime
    breaks: tuple=()

    def __post_init__(self):
        if self.end<=self.start: raise ValueError('Schichtende muss nach Beginn liegen')
        previous=self.start
        for begin,end in self.breaks:
            if not previous<begin<end<self.end: raise ValueError('Pausen müssen geordnet innerhalb der Schicht liegen')
            previous=end
        # Klärung aller UTC-Endpunkte, niemals fold=0 als stille Annahme.
        for moment in [self.start,self.end]+[t for pair in self.breaks for t in pair]: utc_minute(moment)

    @cached_property
    def start_utc(self): return utc_minute(self.start)
    @cached_property
    def end_utc(self): return utc_minute(self.end)
    @cached_property
    def work(self):
        points=[self.start]+[t for pause in self.breaks for t in pause]+[self.end]
        return tuple((points[i],points[i+1]) for i in range(0,len(points),2))
    @cached_property
    def minutes(self): return sum(utc_minute(b)-utc_minute(a) for a,b in self.work)
    def covers(self,slot):
        return any(a<=slot.start and b>=slot.end for a,b in self.work)


@dataclass(frozen=True)
class Slot:
    branch: str
    start: datetime
    end: datetime
    minimum: int
    demand: int
    roles: dict


@dataclass(frozen=True)
class Assignment:
    employee: str
    shift: Shift
    role: str

    @property
    def key(self): return f'{self.employee}|{self.shift.key}|{self.role}'


@dataclass
class PlanningContext:
    """Phase 4: zusätzliche Sperren, bestehende Zuweisungen und feste Randdienste."""
    unavailable: dict=field(default_factory=dict)
    previous_keys: set=field(default_factory=set)
    locked: list=field(default_factory=list)
    reserve: list=field(default_factory=list)
    leave_credits: dict=field(default_factory=dict)
