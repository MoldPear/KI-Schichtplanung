"""Hypothetische Kapazitätsrechnung, getrennt von der Nachfrageprognose."""
from dataclasses import dataclass
from pathlib import Path
import json
import math
import numpy as np
import pandas as pd


@dataclass(frozen=True)
class CapacityAssumptions:
    orders_per_employee_hour: float=6.0
    minimum_staff: int=2

    def __post_init__(self):
        if isinstance(self.orders_per_employee_hour,bool) or not math.isfinite(self.orders_per_employee_hour) or self.orders_per_employee_hour<=0:
            raise ValueError('Kapazität muss endlich und positiv sein')
        if isinstance(self.minimum_staff,bool) or not isinstance(self.minimum_staff,int) or self.minimum_staff<0:
            raise ValueError('Mindestbesetzung muss eine nichtnegative ganze Zahl sein')


def load_capacity_assumptions(path=None):
    """Kapazität aus dem zentralen Planungsprofil, ohne Trainingskonstanten."""
    path=Path(path or Path(__file__).resolve().parents[2]/'config/planning.json')
    policy=json.loads(path.read_text(encoding='utf-8'))
    return CapacityAssumptions(policy['orders_per_employee_hour'],policy['minimum_staff'])


def staff_required(orders,open_hours,assumptions):
    if not math.isfinite(orders) or orders<0 or not math.isfinite(open_hours) or not 0<=open_hours<=4:
        raise ValueError('Ungültige Nachfrage oder Öffnungsdauer')
    if open_hours==0:
        if orders>0: raise ValueError('Positive Nachfrage bei geschlossener Filiale')
        return 0
    return max(assumptions.minimum_staff,math.ceil(orders/(assumptions.orders_per_employee_hour*open_hours)))


def derive_staff(frame,assumptions):
    result=frame.copy()
    result['required_staff']=[staff_required(float(r.predicted_orders),float(r.open_hours),assumptions) for r in frame.itertuples()]
    result['orders_per_employee_hour']=assumptions.orders_per_employee_hour
    result['minimum_staff']=assumptions.minimum_staff
    result['staff_hours']=result.required_staff*result.open_hours
    result['staff_equivalent_4h']=result.staff_hours/4
    result['capacity_origin']='hypothetical_not_validated'
    return result


def compare_plan(forecasts,shifts):
    """Planreferenz: Brutto-Personalstunden über lokale Zeitüberlappung.

    Keine Pausen-, Qualifikations- oder Rechtsprüfung. Unklare DST-Schichten
    sperren betroffene Vergleichsfenster; keine stille Dauerkorrektur.
    """
    result=forecasts.copy()
    totals=[]; uncertain=[]
    groups={b:g for b,g in shifts.groupby('branch_id')}
    for row in forecasts.itertuples():
        t=pd.Timestamp(row.timestamp); end=t+pd.Timedelta(hours=4)
        group=groups.get(row.branch_id)
        if group is None: totals.append(np.nan); uncertain.append(True); continue
        a=pd.to_datetime(group.start_local); b=pd.to_datetime(group.end_local)
        mask=(a<end)&(b>t)
        invalid=bool((group.loc[mask,'time_status']!='valid').any())
        hours=sum((min(finish,end)-max(begin,t)).total_seconds()/3600 for begin,finish in zip(a[mask],b[mask]))
        totals.append(np.nan if invalid else hours)
        uncertain.append(invalid)
    result['historical_plan_staff_hours']=totals
    result['historical_plan_equivalent_4h']=result.historical_plan_staff_hours/4
    result['historical_time_uncertain']=uncertain
    result['difference_equivalent_4h']=result.staff_equivalent_4h-result.historical_plan_equivalent_4h
    return result
