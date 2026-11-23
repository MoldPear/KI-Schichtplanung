"""Personnel snapshot and reserve regressions plus the previous 33 tests."""
from copy import deepcopy
import unittest
import engine as en
import scenario as sc
import personnel_scenarios as ps
from compare_roles import read
from test_hybrid import HybridTests,ExperimentTests,RoleTests


class PersonnelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=read(ps.SOURCE/'personnel.json');cls.credits=read(ps.SOURCE/'leave_credits.json')

    def test_six_changes_keep_ids_and_protected_attributes(self):
        p,c=ps.six(self.base);g=ps.guards(p,True)
        self.assertEqual(len(c),6);self.assertEqual(len(p),173)
        ps.invariants(self.base,p,self.credits,g)
        self.assertEqual(sum(d.net for d in g),50*60)
        for i,r in [('M0025','KUECHE'),('M0153','KASSE'),('M0080','KASSE')]:self.assertIn(r,en.qualified(p[i]))

    def test_midnight_extension_is_following_day_not_zero_length(self):
        p,_=ps.six(self.base);q=next(r for r in p['M0066']['details'][ps.AV] if r['wochentag']=='So')
        self.assertEqual((q['verfuegbar_bis'],q['bis_folgetag']),('00:00','Ja'))
        self.assertTrue(en.contains(sc.weekly(p['M0066']),6*1440+930,10080))

    def test_reserve_activation_not_double_counted(self):
        p,_=ps.six(self.base);g=ps.guards(p,True);en.prepare_people(p)
        self.assertTrue(ps.plan_ok([g[0]],p,self.credits,g))

    def test_no_changes_to_youth_or_call_contracts_accepted(self):
        p=ps.clean(self.base);i=next(i for i,x in p.items() if x['attributes']['geburtsdatum'][:10]>'2008-11-16')
        p[i]['attributes']['flex_obergrenze_stunden']=48
        with self.assertRaises(AssertionError):ps.invariants(self.base,p,self.credits,ps.guards(p))

    def test_capacity_increase_requires_measured_saturation(self):
        _,f=sc.load();p=ps.clean(self.base);changes=[]
        out=ps.propose_caps(p,[],en.demand_rows(f,6),self.credits,ps.guards(p),changes)
        self.assertFalse(changes);self.assertEqual(out,ps.clean(self.base))

    def test_pruning_does_not_remove_needed_training(self):
        from run_personnel import prune
        p,c=ps.six(self.base);g=ps.guards(p,True)
        row=en.Duty('M0153','F04','KASSE',2*1440+1140,3*1440+60).row()
        out,kept,removed=prune(self.base,p,c,[{'plan':[row]}],self.credits,g)
        self.assertIn('KASSE',en.qualified(out['M0153']))
        self.assertTrue(any(v['employee_id']=='M0153' for v in kept))
        self.assertTrue(removed)


if __name__=='__main__':unittest.main(verbosity=2)
