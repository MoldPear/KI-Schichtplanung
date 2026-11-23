"""Summarize independently verified diagnostic coverage, including every gap."""
import csv,json
from pathlib import Path
from collections import defaultdict

HERE=Path(__file__).resolve().parent
def main():
 result=json.loads((HERE/'minimum_slack_result.json').read_text(encoding='utf8'))
 plan=json.loads((HERE/'minimum_slack_plan.json').read_text(encoding='utf8'))
 totals=defaultdict(lambda:defaultdict(float)); windows=[]
 for kind,field in [('Personal','shortage'),('Mindestbesetzung','minimum_shortage'),('Kasse','role_KASSE'),('Kueche','role_KUECHE')]:
  current=None
  for row in sorted(plan['coverage'],key=lambda r:(r['branch_id'],r['start'])):
   if kind in ('Kasse','Kueche'):
    # Use unfilled_roles from the full plan, including slots without staff gaps.
    roles=dict(part.split(':') for part in row['unfilled_roles'].split(', ') if part)
    gap=int(roles.get('KASSE' if kind=='Kasse' else 'KUECHE',0))
   else: gap=row[field]
   hours=gap*row['slot_hours']
   totals[row['branch_id']][kind]+=hours
   if not gap: current=None; continue
   if current and current['branch']==row['branch_id'] and current['end']==row['start'] and current['gap']==gap:
    current['end']=row['end'];current['person_hours']+=hours
   else:
    current=dict(kind=kind,branch=row['branch_id'],start=row['start'],end=row['end'],gap=gap,person_hours=hours)
    windows.append(current)
 with (HERE/'minimum_slack_windows.csv').open('w',encoding='utf-8-sig',newline='') as f:
  writer=csv.DictWriter(f,fieldnames=['kind','branch','start','end','gap','person_hours']);writer.writeheader();writer.writerows(windows)
 summary=dict(status=result['status'],objective=result['objective'],available_objective=result.get('available_objective',result['objective']),solution_source=result.get('solution_source','solver'),bound=result['bound'],lower_bound_hours=result['bound']*.25,seconds=result['seconds'],by_branch=dict(totals),largest_windows=sorted(windows,key=lambda r:-r['person_hours'])[:24])
 (HERE/'minimum_slack_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps(summary,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
