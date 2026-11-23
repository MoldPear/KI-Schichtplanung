"""Loss-free role assignment regressions, including all earlier 26 tests."""
from copy import deepcopy
from dataclasses import replace
import unittest
from unittest.mock import patch
import engine as en
import scenario as sc
import role_strategy as rs
import hybrid as hy
from audit_hybrid import check_pair,geometry
from compare_roles import serialize
from test_roles import ExperimentTests,RoleTests


class HybridTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):RoleTests.setUpClass()

    def fixture(self,ids=('M0001',)):
        return RoleTests().setup_people(ids)

    def test_aggregate_improvement_cannot_create_a_new_cash_gap(self):
        p,c=self.fixture(('M0001','M0002','M0003'))
        a=en.Duty('M0001','F01','KASSE',600,960)
        others=[en.Duty('M0002','F01','KASSE',600,900),en.Duty('M0003','F01','KUECHE',600,780)]
        rows=[('F01',q,3) for q in range(40,64)];plan=others+[a]
        unsafe,_=rs.relabel(rows,plan,p,c,[],others,2)
        safe,info=hy.postprocess(rows,plan,p,c,[],others,2)
        self.assertEqual(next(d.role for d in unsafe if d.employee=='M0001'),'KUECHE')
        self.assertEqual(next(d.role for d in safe if d.employee=='M0001'),'KASSE')
        self.assertIn(info['status'],['FEASIBLE','OPTIMAL'])

    def test_single_person_cannot_cover_both_roles(self):
        p,c=self.fixture();a=en.Duty('M0001','F01','KASSE',600,780);rows=[('F01',q,2) for q in a.slots]
        out,_=hy.postprocess(rows,[a],p,c,[],seconds=2)
        self.assertEqual(out,[a]);self.assertEqual(en.metrics(rows,out,p)[0]['All']['role_gap_hours'],3)

    def test_existing_qualification_can_close_gap_without_other_change(self):
        p,c=self.fixture(('M0001','M0002'))
        a=en.Duty('M0001','F01','KASSE',600,780);b=replace(a,employee='M0002')
        rows=[('F01',q,2) for q in a.slots];plan=[a,b]
        out,info=hy.postprocess(rows,plan,p,c,[],[a],2)
        before,_=serialize('before',rows,plan,p,c,[],{'status':'TEST'})
        after,_=serialize('after',rows,out,p,c,[],info)
        check_pair(before,after,p,c,rows)
        self.assertEqual(after['metrics']['All']['role_gap_hours'],0)
        self.assertEqual(geometry(before),geometry(after))

    def test_geometry_checker_rejects_shift_movement(self):
        p,c=self.fixture();a=en.Duty('M0001','F01','KASSE',600,780);rows=[('F01',q,2) for q in range(40,56)]
        before,_=serialize('before',rows,[a],p,c,[],{'status':'TEST'})
        after,_=serialize('after',rows,[replace(a,start=630,end=810)],p,c,[],{'status':'TEST'})
        with self.assertRaises(AssertionError):check_pair(before,after,p,c,rows)

    def test_unknown_keeps_original_and_has_no_optimality_claim(self):
        p,c=self.fixture();a=en.Duty('M0001','F01','KASSE',600,780);rows=[('F01',q,2) for q in a.slots]
        real=en.cp_model.CpSolver.Solve
        def unknown(solver,model):real(solver,model);return en.cp_model.UNKNOWN
        with patch.object(en.cp_model.CpSolver,'Solve',unknown):out,info=hy.postprocess(rows,[a],p,c,[],seconds=1)
        self.assertEqual(out,[a]);self.assertEqual(info['status'],'FALLBACK')
        self.assertFalse(info['roles_only_optimality_proven']);self.assertFalse(info['global_weekly_optimality_proven'])

    def test_historical_safe_gain_is_at_least_the_proven_seventeen_hours(self):
        RoleTests.setUpClass();p=deepcopy(RoleTests.people);en.prepare_people(p)
        _,forecast=sc.load();rows=en.demand_rows(forecast,6);plan=RoleTests.historical;c=RoleTests.credits;g=en.guards(p)
        out,info=hy.postprocess(rows,plan,p,c,g,en.anchors(),3)
        before,_=serialize('before',rows,plan,p,c,g,{'status':'SAVED'})
        after,_=serialize('after',rows,out,p,c,g,info);check_pair(before,after,p,c,rows)
        self.assertGreaterEqual(before['metrics']['All']['role_gap_hours']-after['metrics']['All']['role_gap_hours'],17)

    def test_combined_entry_point_calls_unchanged_quantity_engine(self):
        p,c=self.fixture();a=en.Duty('M0001','F01','KASSE',600,780);rows=[('F01',q,2) for q in a.slots]
        with patch.object(en,'optimize_branch',return_value=([a],{'status':'FEASIBLE','seconds':1})) as old:
            out,info=hy.plan_then_roles('F01',rows,[a],[],p,c,[],[a],60,1)
        old.assert_called_once_with('F01',rows,[a],[],p,c,[],[a],60)
        self.assertEqual(out,[a]);self.assertFalse(info['global_weekly_optimality_proven'])


if __name__=='__main__':unittest.main(verbosity=2)
