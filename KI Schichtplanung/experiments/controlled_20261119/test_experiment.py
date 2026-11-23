"""Adversarial tests for the isolated experiment; no production imports/writes."""
import copy
from dataclasses import replace
import unittest
from unittest.mock import patch
import scenario as sc
import engine as en
from audit import audit, verify_metrics


class ExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original,cls.forecast=sc.load()

    def setUp(self):
        self.people,_=sc.snapshot(self.original,True)
        self.credits=sc.leave_credit(self.original)
        en.prepare_people(self.people)

    def checked(self,ds,guards=(),credits=None,**kwargs):
        return audit([d.row() for d in ds],self.people,credits or self.credits,[d.row() for d in guards],**kwargs)[0]

    def full_window(self,i='M0001'):
        p=self.people[i];p['attributes']['bereitschaft_nachtschicht']='Ja'
        p['attributes']['wochenendverfuegbar_grundsaetzlich']='Ja'
        p['details']['Verfügbarkeit']=[dict(wochentag=d,verfuegbar_ab='00:00',verfuegbar_bis='00:00',bis_folgetag='Ja') for d in sc.DAYS]
        p['details']['Abwesenheiten']=[]
        en.prepare_people(self.people)
        return p

    def test_identity_and_protected_personnel(self):
        self.assertEqual(len(self.people),173);self.assertEqual(set(self.people),set(self.original))
        for i,p in self.people.items():
            for cat in ['Abwesenheiten','Schulzeiten','Abrufvereinbarungen','Abruf-Referenzfenster']:
                self.assertEqual(p['details'].get(cat,[]),self.original[i]['details'].get(cat,[]))
            self.assertEqual(p['attributes']['geburtsdatum'],self.original[i]['attributes']['geburtsdatum'])
        self.assertEqual(sum(self.credits.values())/60,102)

    def test_fixed_and_all_reserve_activation_feasible(self):
        duties=en.anchors();guards=en.guards(self.people)
        self.assertEqual(sum(d.net for d in guards),2880)
        self.assertTrue(all(en.static_ok(d,self.people[d.employee]) for d in duties+guards))
        self.assertEqual(self.checked(duties,guards)['violations'],[])

    def test_old_24h_profile_rejects_unchanged_reserve_promises(self):
        for p in self.people.values():p['_start_gap']=1440
        checked=self.checked(en.anchors(),en.guards(self.people))
        self.assertEqual(checked['violations'],[dict(code='start_gap',employee='M0137',key='')])

    def test_11h_rest_without_24h_start_gap(self):
        p=self.full_window();ds=[en.Duty('M0001','F01','KASSE',360,540),en.Duty('M0001','F01','KASSE',1200,1380)]
        self.assertTrue(en.compatible_person(ds,p));self.assertEqual(self.checked(ds)['violations'],[])
        p['_start_gap']=1440
        self.assertFalse(en.compatible_person(ds,p))
        self.assertIn('start_gap',[e['code'] for e in self.checked(ds)['violations']])

    def test_rest_overlap_and_double_role_rejected(self):
        p=self.full_window();a=en.Duty('M0001','F01','KASSE',360,540)
        for b in [replace(a,role='KUECHE'),replace(a,start=1185,end=1365)]:
            self.assertFalse(en.compatible_person([a,b],p))
            self.assertIn('rest_or_overlap',[e['code'] for e in self.checked([a,b])['violations']])

    def test_break_and_net_accounting(self):
        p=self.full_window();d=en.Duty('M0001','F01','KASSE',360,870,((540,570),))
        self.assertEqual(d.net,480);self.assertTrue(en.static_ok(d,p))
        self.assertEqual(self.checked([d])['violations'],[])
        for bad in [replace(d,breaks=()),replace(d,breaks=((540,550),)),replace(d,breaks=((600,630),(540,570)))]:
            self.assertFalse(en.static_ok(bad,p));self.assertGreater(self.checked([bad])['violation_count'],0)

    def test_daily_weekly_and_leave_reservations(self):
        p=self.full_window();ds=[en.Duty('M0001','F01','KASSE',day*1440+360,day*1440+870,((day*1440+540,day*1440+570),)) for day in range(6)]
        self.assertFalse(en.compatible_person(ds,p));self.assertIn('weekly_cap_with_leave_reserve',[e['code'] for e in self.checked(ds)['violations']])
        ds=ds[:5];self.assertTrue(en.compatible_person(ds,p))
        self.assertFalse(en.compatible_person(ds,p,15))
        credit=dict(self.credits);credit['M0001']=15
        self.assertIn('weekly_cap_with_leave_reserve',[e['code'] for e in self.checked(ds,credits=credit)['violations']])

    def test_calendar_daily_limit_even_with_11h_rest(self):
        p=self.full_window();a=en.Duty('M0001','F01','KASSE',0,300);b=en.Duty('M0001','F01','KASSE',960,1260)
        self.assertFalse(en.compatible_person([a,b],p))
        self.assertIn('calendar_daily',[e['code'] for e in self.checked([a,b])['violations']])

    def test_35h_gap_must_include_full_weekday(self):
        p=self.full_window();ds=[en.Duty('M0001','F01','KASSE',d*1440+600,d*1440+780) for d in [0,1,2,3,4,6]]
        self.assertTrue(en.compatible_person(ds,p));self.assertEqual(self.checked(ds)['violations'],[])
        # Only long gap is Fri 20:00--Sun 07:00. It contains Saturday and is valid.
        ds[4]=replace(ds[4],start=4*1440+1020,end=4*1440+1200)
        ds[5]=replace(ds[5],start=6*1440+420,end=6*1440+600)
        self.assertTrue(en.compatible_person(ds,p))
        # Approved leave cannot be silently counted as the replacement day.
        p['details']['Abwesenheiten']=[dict(von='2026-11-21',bis='2026-11-21',status='Genehmigt')]
        en.prepare_people(self.people)
        self.assertFalse(en.compatible_person(ds,p))
        self.assertIn('weekday_replacement_rest',[e['code'] for e in self.checked(ds)['violations']])

    def test_youth_and_absence_never_relaxed(self):
        youth=next(i for i,p in self.people.items() if p['attributes']['geburtsdatum'][:10]>'2008-11-16')
        d=en.Duty(youth,self.people[youth]['attributes']['stammfiliale_id'],'KASSE',360,540)
        self.assertFalse(en.static_ok(d,self.people[youth]));self.assertIn('inactive_or_youth',[e['code'] for e in self.checked([d])['violations']])
        p=self.full_window();p['details']['Abwesenheiten']=[dict(von='2026-11-16',bis='2026-11-16',status='Genehmigt')]
        en.prepare_people(self.people);d=replace(d,employee='M0001',branch='F01')
        self.assertFalse(en.static_ok(d,p));self.assertIn('approved_absence',[e['code'] for e in self.checked([d])['violations']])

    def test_same_demand_and_independent_metrics(self):
        totals=[]
        for k in [6,7,8]:
            rows=en.demand_rows(self.forecast,k);mm,_=en.metrics(rows,en.anchors(),self.people)
            _,counts=audit([d.row() for d in en.anchors()],self.people,self.credits)
            verify_metrics(rows,counts,mm);totals.append(mm['All']['required_hours'])
            self.assertEqual(len(rows),2184)
        self.assertGreater(totals[0],totals[1]);self.assertGreater(totals[1],totals[2])

    def test_sickness_clips_coverage_not_reserved_budget(self):
        p=self.full_window();d=en.Duty('M0001','F01','KASSE',360,540)
        absent={'M0001':[(420,480)]};rows=[('F01',q,2) for q in range(24,36)]
        mm,_=en.metrics(rows,[d],self.people,absent)
        self.assertEqual(mm['All']['net_hours'],2)
        checked,counts=audit([d.row()],self.people,self.credits,absent=absent)
        verify_metrics(rows,counts,mm)
        self.assertEqual(checked['unused_cap_by_employee']['M0001'],37)
        self.assertFalse(en.static_ok(d,p,now=0,absent=absent))

    def test_call_notice_cannot_be_bypassed_for_new_repair(self):
        i=next(i for i,p in self.people.items() if p['attributes']['arbeit_auf_abruf']=='Ja')
        p=self.people[i];self.full_window(i)
        p['details']['Abruf-Referenzfenster']=[dict(wochentag=d,referenzzeit_von='00:00',referenzzeit_bis='00:00',bis_folgetag='Ja') for d in sc.DAYS]
        en.prepare_people(self.people)
        role=en.qualified(p)[0];d=en.Duty(i,p['attributes']['stammfiliale_id'],role,3600,3780)
        self.assertFalse(en.static_ok(d,p,now=3480))
        self.assertIn('call_notice',[e['code'] for e in self.checked([d],now=3480,new_keys=[d.key])['violations']])

    def test_cp_matches_rule_checker_and_reserve_not_double_counted(self):
        p=self.full_window();people={'M0001':p};credit={'M0001':0}
        a=en.Duty('M0001','F01','KASSE',360,540);b=replace(a,start=1200,end=1380)
        rows=[('F01',q,2) for q in a.slots+b.slots]
        chosen,info=en.solve_branch('F01',rows,[a,b],[],people,credit,[],[a,b],3)
        self.assertEqual({d.key for d in chosen},{a.key,b.key})
        self.assertIn(info['status'],['OPTIMAL','FEASIBLE'])
        self.assertEqual(audit([d.row() for d in chosen],people,credit)[0]['violation_count'],0)
        # Reserve occupies budget exactly once, even when activated for coverage.
        chosen,info=en.solve_branch('F01',rows,[a],[],people,credit,[a],[a],3)
        self.assertEqual([d.key for d in chosen],[a.key])

    def test_cp_unknown_is_not_feasible_or_optimal(self):
        p=self.full_window();d=en.Duty('M0001','F01','KASSE',360,540)
        original_solve=en.cp_model.CpSolver.Solve
        def unknown(solver,model):
            original_solve(solver,model)
            return en.cp_model.UNKNOWN
        with patch.object(en.cp_model.CpSolver,'Solve',unknown):
            chosen,info=en.solve_branch('F01',[('F01',24,2)],[d],[],{'M0001':p},{'M0001':0},[],[d],1)
        self.assertEqual(info['status'],'FALLBACK_GREEDY')
        self.assertFalse(info['coverage_optimality_proven']);self.assertEqual(chosen,[d])

    def test_greedy_uses_actual_gain_not_short_shift_density_ties(self):
        p=self.full_window();short=en.Duty('M0001','F01','KASSE',360,540)
        long=replace(short,end=870,breaks=((540,570),))
        rows=[('F01',q,2) for q in range(24,58)]
        chosen,_=en.greedy(rows,[short,long],[],{'M0001':p},{'M0001':0},[])
        self.assertEqual(chosen,[long])

    def test_cp_neighborhood_returns_auditable_full_plan(self):
        p=self.full_window();a=en.Duty('M0001','F01','KASSE',360,540)
        b=replace(a,start=1200,end=1380);rows=[('F01',q,2) for q in a.slots+b.slots]
        chosen,info=en.optimize_branch('F01',rows,[a,b],[a],{'M0001':p},{'M0001':0},[],[a,b],3)
        self.assertEqual({d.key for d in chosen},{a.key,b.key})
        self.assertEqual(audit([d.row() for d in chosen],{'M0001':p},{'M0001':0})[0]['violation_count'],0)


if __name__=='__main__':unittest.main(verbosity=2)
