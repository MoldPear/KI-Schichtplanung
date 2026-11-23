"""Targeted consent validation; previous tests are run by the main series."""
from copy import deepcopy
import unittest
import personnel_scenarios as ps
import run_target_personnel as target
import engine as en
from compare_roles import read


class TargetTests(unittest.TestCase):
    def setUp(self):self.base=read(ps.SOURCE/'personnel.json')

    def test_only_declared_adult_consents_accepted(self):
        c=[];p=target.consent(self.base,c);ref=target.validate_consents(self.base,p,c)
        self.assertEqual(len(c),15)
        for i in target.NIGHT:self.assertEqual(ref[i]['attributes']['bereitschaft_nachtschicht'],'Ja')
        self.assertEqual(set(p),set(self.base))

    def test_undeclared_consent_rejected(self):
        p=ps.clean(self.base);p['M0001']['attributes']['bereitschaft_nachtschicht']='Ja'
        with self.assertRaises(AssertionError):target.validate_consents(self.base,p,[])

    def test_logged_change_required(self):
        p=target.consent(self.base,[])
        with self.assertRaises(AssertionError):target.validate_consents(self.base,p,[])

    def test_repeated_cap_changes_collapse_to_original_and_final(self):
        c=[dict(employee_id='M0012',action='attribute',field='flex_obergrenze_stunden',old=35,new=39,reason='a'),
           dict(employee_id='M0012',action='attribute',field='flex_obergrenze_stunden',old=39,new=41.5,reason='b')]
        out=target.compact_attributes(c)
        self.assertEqual(len(out),1);self.assertEqual((out[0]['old'],out[0]['new']),(35,41.5))

    def test_measured_reserve_is_held_and_not_base_coverage(self):
        p,c=ps.six(self.base);credits=read(ps.SOURCE/'leave_credits.json');gg=ps.guards(p,True)
        duty=en.Duty('M0001','F01','KASSE',3480,3690)
        result={'plan':[duty.row()]};repair={'plan':[duty.row()],'absent':{'M0001':[(3600,5040)]},'independent_repair':{'additional_staff_gap_hours':1.5}}
        rows=[('F01',q,2) for q in range(232,246)]
        people,newguards,reserve=target.measured_reserve(p,c,result,{'cp_hybrid_M0001_bounded':repair},rows,credits,gg)
        self.assertEqual(reserve['employee_id'],'M0033')
        self.assertEqual(sum(d.net for d in newguards),53*60)
        self.assertEqual(result['plan'],[duty.row()])
        en.prepare_people(people)
        self.assertTrue(ps.plan_ok([duty],people,credits,newguards))


if __name__=='__main__':unittest.main(verbosity=2)
