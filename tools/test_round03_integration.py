"""Integration boundary tests: official scope, units, stages and inactive prior."""
import copy,unittest
from attribute_correctness_regression import stale_support_evidence
from round03_round02_archive import normalized_states
class IntegrationTests(unittest.TestCase):
    def fixture(self):
        face=dict(gt=7,type='cylinder',gt_points=10000)
        model=dict(id=1,type='cylinder',coefficients=[0,0,0,0,0,1,1],actual_support=10000,stored_support=12000,fit_threshold=.1,rmse=.02,actual_rmse=.01,faces={'7':dict(coverage=.99,purity=.99)})
        return face,model
    def test_inactive_prior_not_a_cause(self):
        text=stale_support_evidence(0.,0.)
        self.assertIn('does not establish',text);self.assertNotIn('can change this active',text)
    def test_active_prior_is_explicit(self):self.assertIn('active cost term',stale_support_evidence(.4,.4))
    def test_unknown_prior_not_called_active(self):self.assertNotIn('can change this active',stale_support_evidence(None,None))
    def test_p80_not_relabelled_true_rmse(self):
        face,m=self.fixture();r=normalized_states({'surface_fitted':dict(ownership='overlapping potential',models=[m])},face,'sealed')[0]
        self.assertIsNone(r['best_same_type']['geometry_rmse']);self.assertEqual(r['best_same_type']['reported_rmse'],.02)
        self.assertIsNone(r['exclusive_fragment_count'])
    def test_exclusive_uses_actual_rmse_and_support(self):
        face,m=self.fixture();r=normalized_states({'joint_0':dict(ownership='exclusive',models=[m])},face,'sealed')[0]
        self.assertEqual(r['best_same_type']['geometry_rmse'],.01);self.assertEqual(r['best_same_type']['points'],10000)
    def test_absent_stage_not_zero_filled(self):
        face,m=self.fixture();rows=normalized_states({'final':dict(ownership='exclusive',models=[m])},face,'sealed')
        self.assertEqual([r['stage'] for r in rows],['final'])
    def test_below_archive_scope_rejected(self):
        face,m=self.fixture();face['gt_points']=9999
        with self.assertRaisesRegex(ValueError,'scope'):normalized_states({'initial':dict(ownership='exclusive',models=[])},face,'sealed')
    def test_same_type_witness_distinct_from_other_type(self):
        face,m=self.fixture();m['type']='plane';r=normalized_states({'final':dict(ownership='exclusive',models=[m])},face,'sealed')[0]
        self.assertIsNone(r['best_same_type']);self.assertFalse(r['adequate_same_type_support']);self.assertEqual(r['best_any_type']['type'],'plane')
if __name__=='__main__':unittest.main()
