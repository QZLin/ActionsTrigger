import unittest

from actions_trigger.rest_api import AttrDict


class AttrDictTestCase(unittest.TestCase):
    def test_attribute_access(self):
        a = AttrDict()
        a.test = 1
        print(a)
        self.assertEqual(a['test'], 1)

    def test_from_dict(self):
        a = AttrDict.from_dict({'test': 2})
        self.assertEqual(a.test, 2)
        self.assertIsNone(a.missing)


class ActionsCmdTestCase(unittest.TestCase):
    def test_escapes_workflow_command_data(self):
        from unittest.mock import patch
        from actions_trigger.actions_cmd import ActionsCmd
        with patch('builtins.print') as output:
            ActionsCmd.error('50%\r\nnext')
        output.assert_called_once_with('::error::50%25%0D%0Anext')


if __name__ == '__main__':
    unittest.main()
