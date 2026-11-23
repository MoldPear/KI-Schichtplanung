"""Regression tests for role priorities, exact diagnosis and repair protection."""
from copy import deepcopy
from dataclasses import replace
import json
import unittest
from unittest.mock import patch
import engine as en
import scenario as sc
import role_strategy as rs
from audit import audit
from test_experiment import ExperimentTests  # Run all unchanged legacy regressions too.


class RoleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=sc.HERE/'runs/20261119T094306_631684Z'
        cls.people=json.loads((cls.source/'targeted_caps_personnel.json').read_text(encoding='utf-8'))
        cls.credits=json.loads((cls.source/'targeted_caps_leave_credits.json').read_text(encoding='utf-8'))
        cls.historical=[rs.from_row(r) for r in json.loads((cls.source/'targeted_caps_k6_cp_sat.json').read_text(encoding='utf-8'))['plan']]

    def setup_people(self,ids=('M0001',)):
        people={i:deepcopy(self.people['M0001']) for i in ids}
        for i,p in people.items():
            p['attributes'].update(mitarbeiter_id=i,flex_obergrenze_stunden=48,bereitschaft_nachtschicht='Ja',wochenendverfuegbar_grundsaetzlich='Ja')
            p['details']['Abwesenheiten']=[]
            p['details']['Verfügbarkeit']=[dict(wochentag=day,verfuegbar_ab='00:00',verfuegbar_bis='00:00',bis_folgetag='Ja') for day in sc.DAYS]
        en.prepare_people(people);return people,{i:0 for i in people}

    def test_seven_relabels_are_real_17h_gain_without_temporal_change(self):
        p=deepcopy(self.people);en.prepare_people(p);plan=rs.seven_relabels(self.historical,p)
        _,forecast=sc.load();rows=en.demand_rows(forecast,6)
        a=en.metrics(rows,self.historical,p)[0]['All'];b=en.metrics(rows,plan,p)[0]['All']
        self.assertEqual(a['role_gap_hours']-b['role_gap_hours'],17)
        for field in ['net_hours','covered_hours','wage_cost_eur']:self.assertEqual(a[field],b[field])
        self.assertEqual(sum(a.key!=b.key for a,b in zip(self.historical,plan)),7)
        self.assertEqual(audit([d.row() for d in plan],p,self.credits,[d.row() for d in en.guards(p)])[0]['violation_count'],0)

    def test_cp_role_only_reaches_diagnosed_gain(self):
        p=deepcopy(self.people);en.prepare_people(p);_,forecast=sc.load();rows=en.demand_rows(forecast,6)
        warm=rs.seven_relabels(self.historical,p)
        out,info=rs.relabel(rows,warm,p,self.credits,en.guards(p),en.anchors(),3)
        self.assertIn(info['status'],['FEASIBLE','OPTIMAL'])
        self.assertLessEqual(en.metrics(rows,out,p)[0]['All']['role_gap_hours'],85.5)
        geometry=lambda ds:sorted((d.employee,d.start,d.end,d.breaks) for d in ds)
        self.assertEqual(geometry(out),geometry(self.historical))

    def test_roles_win_over_additional_quantity_and_legacy_is_unchanged(self):
        p,credits=self.setup_people(('M0001','M0002','M0003','M0004'))
        fixed=[en.Duty('M0002','F01','KASSE',600,780),en.Duty('M0003','F01','KASSE',1020,1380),en.Duty('M0004','F01','KUECHE',1020,1380)]
        early=en.Duty('M0001','F01','KUECHE',600,780);late=en.Duty('M0001','F01','KASSE',1020,1380)
        rows=[('F01',q,4) for q in list(early.slots)+list(late.slots)]
        old,_=en.solve_branch('F01',rows,[early,late],fixed,p,credits,[],fixed+[late],3)
        new,_=rs.solve(rows,[early,late],fixed,p,credits,[],fixed+[late],3)
        self.assertIn(late,old);self.assertIn(early,new);self.assertNotIn(late,new)
        self.assertLess(rs.quality(rows,new,p),rs.quality(rows,old,p))
        self.assertLess(en.metrics(rows,new,p)[0]['All']['covered_hours'],en.metrics(rows,old,p)[0]['All']['covered_hours'])

    def test_person_cannot_fill_two_simultaneous_roles(self):
        p,c=self.setup_people();a=en.Duty('M0001','F01','KASSE',600,780);b=replace(a,role='KUECHE')
        rows=[('F01',q,2) for q in a.slots]
        out,_=rs.solve(rows,[a,b],[],p,c,[],[a],2)
        self.assertEqual(len(out),1);self.assertEqual(audit([d.row() for d in out],p,c)[0]['violation_count'],0)

    def test_reserve_activation_consumes_budget_once(self):
        p,c=self.setup_people();p['M0001']['attributes']['flex_obergrenze_stunden']=3
        a=en.Duty('M0001','F01','KASSE',600,780);rows=[('F01',q,2) for q in a.slots]
        out,info=rs.solve(rows,[a],[],p,c,[a],[a],2)
        self.assertIn(info['status'],['FEASIBLE','OPTIMAL']);self.assertEqual(out,[a])

    def test_unknown_keeps_fallback_and_never_claims_optimal(self):
        p,c=self.setup_people();a=en.Duty('M0001','F01','KASSE',600,780);rows=[('F01',q,2) for q in a.slots]
        real=en.cp_model.CpSolver.Solve
        def unknown(solver,model):real(solver,model);return en.cp_model.UNKNOWN
        with patch.object(en.cp_model.CpSolver,'Solve',unknown):out,info=rs.solve(rows,[a],[],p,c,[],[a],1)
        self.assertEqual(out,[a]);self.assertEqual(info['status'],'FALLBACK');self.assertFalse(info['global_optimality_proven'])

    def test_bounded_pool_locks_begun_explicit_and_illness_duties(self):
        p,c=self.setup_people(('M0001','M0002','M0003','M0004'))
        begun=en.Duty('M0001','F01','KASSE',3300,3810,((3480,3510),))
        promised=en.Duty('M0002','F01','KASSE',3900,4080)
        sick=en.Duty('M0003','F01','KASSE',3600,3780)
        future=en.Duty('M0004','F01','KASSE',3900,4080)
        base=[begun,promised,sick,future];too_far=replace(future,start=3750,end=3930)
        pool,fixed,movable=rs.bounded_pool([],base+[too_far],base,p,[],{'M0003':[(3600,5040)]},3480,[promised])
        self.assertEqual(movable,[future]);self.assertNotIn(too_far,pool)
        self.assertEqual(set(fixed),{begun,promised,sick})

    def test_repair_floor_forbids_moving_a_gap_elsewhere(self):
        p,c=self.setup_people(('M0001','M0002'))
        a=en.Duty('M0001','F01','KASSE',3600,3780);b=replace(a,start=3900,end=4080)
        kitchen=en.Duty('M0002','F01','KUECHE',3600,3780)
        rows=[('F01',q,2) for q in list(a.slots)+list(b.slots)]
        floor=en.coverage(rows,[a,kitchen])
        out,_=rs.solve(rows,[a,b],[kitchen],p,c,[],[a,kitchen],2,floors=floor)
        self.assertIn(a,out);self.assertNotIn(b,out)

    def test_duty_starting_exactly_at_report_is_already_protected(self):
        p,c=self.setup_people();d=en.Duty('M0001','F01','KASSE',3480,3660)
        pool,fixed,movable=rs.bounded_pool([], [d], [d], p, [], {}, 3480)
        self.assertEqual(fixed,[d]);self.assertEqual(movable,[]);self.assertEqual(pool,[])


if __name__=='__main__':unittest.main(verbosity=2)
