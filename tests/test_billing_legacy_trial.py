import unittest
from unittest import mock

import billing


class LegacyTrialTest(unittest.TestCase):
    def active(self, trial_ends):
        return {'plan': 'starter', 'interval': 'monthly', 'subscription_id': 'gid://s/1', 'trial_ends': trial_ends}

    def run_subscribe(self, trial_ends):
        graphql = mock.Mock(return_value={'appSubscriptionCreate': {
            'userErrors': [], 'confirmationUrl': 'https://admin.shopify.com/store/x/charges/confirm'}})
        with mock.patch.object(billing, '_local_shop', return_value=False), \
                mock.patch.object(billing, 'ensure_synced', return_value=self.active(trial_ends)), \
                mock.patch.object(billing, 'test_charges', return_value=True), \
                mock.patch.object(billing, '_graphql', graphql):
            return billing.subscribe('x.myshopify.com', 'starter', 'monthly'), graphql

    def test_same_plan_without_trial_is_unchanged(self):
        result, graphql = self.run_subscribe(None)
        self.assertTrue(result.get('unchanged'))
        graphql.assert_not_called()

    def test_legacy_trial_is_replaced_without_trial(self):
        result, graphql = self.run_subscribe(1900000000)
        self.assertIn('confirmation_url', result)
        self.assertEqual(graphql.call_args[0][2]['trialDays'], 0)


if __name__ == '__main__':
    unittest.main()
