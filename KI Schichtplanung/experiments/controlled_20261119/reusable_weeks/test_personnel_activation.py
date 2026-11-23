"""Regression checks for optional employment and unchanged hard contracts."""
import unittest,pickle,copy
from collections import defaultdict
from refine_personnel import HERE,OUT,cp_model,resource_model

class ActivationContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (OUT/'fresh_library.pkl').open('rb') as f:cls.p,cls.patterns=pickle.load(f)

    def solve_employee(self,k,employment=None,no_work=False):
        p=self.p;e=p['employees'][k];items=self.patterns[k][0]
        q=dict(p,employees={k:e},assignments=items,slots=[s for s in p['slots'] if s.branch==e.home])
        model=cp_model.CpModel();x=[model.NewBoolVar(f'x{i}') for i in range(len(items))]
        active={k:model.NewBoolVar('employed_'+k)} if k.startswith('SYN_') else {}
        snapshot=copy.deepcopy(p['policy'])
        by={k:list(range(len(items)))};resource_model(model,x,q,by,active)
        if employment is not None:model.Add(active[k]==employment)
        for v in x:model.Add(v==int(not no_work))
        solver=cp_model.CpSolver();solver.parameters.num_search_workers=1
        status=solver.Solve(model)
        self.assertEqual(p['policy'],snapshot)
        return status

    def test_unselected_optional_employee_is_not_employed(self):
        self.assertEqual(self.solve_employee('SYN_F01_01',employment=0,no_work=True),cp_model.OPTIMAL)

    def test_selected_optional_contract_minimum_is_hard(self):
        self.assertEqual(self.solve_employee('SYN_F01_01',employment=1,no_work=True),cp_model.INFEASIBLE)

    def test_selected_optional_legal_week_stays_feasible(self):
        self.assertEqual(self.solve_employee('SYN_F01_01',employment=1),cp_model.OPTIMAL)

    def test_original_contract_cannot_be_deactivated(self):
        k=next(k for k,e in self.p['employees'].items() if not k.startswith('SYN_') and not e.minor(self.p['start'].date()) and float(e.attributes['flex_untergrenze_stunden'])>0 and not self.p['context'].leave_credits.get(k) and not any(a.employee==k for a in self.p['context'].locked+self.p['context'].reserve))
        self.assertEqual(self.solve_employee(k,no_work=True),cp_model.INFEASIBLE)

    def test_immutable_incoming_employee_cannot_be_deactivated(self):
        self.assertEqual(self.solve_employee('SYN_F02_02',employment=0,no_work=True),cp_model.INFEASIBLE)

if __name__=='__main__':unittest.main()
