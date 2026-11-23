"""The extra reserve must be held inside an unchanged minijob weekly ceiling."""
import unittest
from copy import deepcopy
import engine as en
import scenario as sc
import personnel_scenarios as ps
import run_final_personnel as final
import run_personnel as runner
from compare_roles import read


class ReserveTests(unittest.TestCase):
    def test_report_handles_new_qualification_rows(self):
        m=en.metrics([],[],{})[0];r={'metrics':m,'search':{'seconds':0,'status':'TEST'}}
        case={'additional_staff_gap_hours':0,'additional_role_gap_hours':0,'additional_minimum_gap_hours':0,'changed_original_duties':0}
        repairs={f'cp_hybrid_{name}_{scope}':{'independent_repair':case} for name in sc.SCENARIOS for scope in ['additions','bounded']}
        q={'employee_id':'M0058','sheet':'Qualifikationen','action':'append','old':None,'new':{'qualifikation_code':'KUECHE','niveau':2}}
        variants={'test':{'result':r,'guards':[],'changes':[q],'repairs':repairs}}
        text=runner.report(sc.HERE,variants,{'test_greedy_hybrid':r},[])
        self.assertIn('M0058',text);self.assertIn('KUECHE Niveau fehlt -> 2',text)

    def test_late_reserve_keeps_nine_hour_ceiling_and_consumes_four(self):
        p,_=ps.six(read(ps.SOURCE/'personnel.json'));c=[];p,gg=final.late_reserve(p,c,ps.guards(p,True));en.prepare_people(p)
        duty=gg[-1];self.assertTrue(en.static_ok(duty,p['M0167']))
        self.assertEqual(duty.net,240);self.assertEqual(p['M0167']['attributes']['flex_obergrenze_stunden'],9)
        regular=en.Duty('M0167','F04','SERVICE',5*1440+930,5*1440+1230)
        self.assertTrue(en.compatible_person([duty,regular],p['M0167']))
        too_long=en.Duty('M0167','F04','SERVICE',5*1440+930,5*1440+1290)
        self.assertFalse(en.compatible_person([duty,too_long],p['M0167']))

    def test_noon_alignment_preserves_existing_reserve_net_hours(self):
        p,_=ps.six(read(ps.SOURCE/'personnel.json'));c=[]
        ps.window(p,'M0033',2,780,960,c,'test')
        old=en.Duty('M0033','F01','GETRAENKE',3660,3840)
        p,gg=final.late_reserve(p,c,ps.guards(p,True)+[old]);en.prepare_people(p)
        new=next(d for d in gg if d.employee=='M0033')
        self.assertEqual((new.start,new.end,new.net),(3600,3780,old.net))
        self.assertTrue(en.static_ok(new,p['M0033']))

    def test_cumulative_deltas_include_prior_experiment_assumptions(self):
        original,_=sc.load();p,_=ps.six(read(ps.SOURCE/'personnel.json'))
        changes=final.cumulative_deltas(original,p)
        self.assertTrue(any(c['employee_id']=='M0002' and c.get('field')=='flex_obergrenze_stunden' for c in changes))
        self.assertTrue(any(c['employee_id']=='M0058' and c['sheet']=='Qualifikationen' for c in changes))
        reconstructed=ps.clean(original)
        for c in changes:
            i=c['employee_id']
            if c['action']=='attribute':reconstructed[i]['attributes'][c['field']]=c['new']
            elif c['action']=='append':reconstructed[i]['details'].setdefault(c['sheet'],[]).append(deepcopy(c['new']))
            else:
                rows=reconstructed[i]['details'][c['sheet']];rows[rows.index(c['old'])]=deepcopy(c['new'])
        for i,x in p.items():
            self.assertEqual(x['attributes'],reconstructed[i]['attributes'])
            for cat in [ps.AV,'Qualifikationen']:
                strip=lambda r:{k:v for k,v in r.items() if not k.startswith('experiment_')}
                for r in x['details'].get(cat,[]):self.assertIn(strip(r),[strip(z) for z in reconstructed[i]['details'].get(cat,[])])


if __name__=='__main__':unittest.main(verbosity=2)
