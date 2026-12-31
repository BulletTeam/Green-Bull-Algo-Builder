import unittest
import release_ci_gate as gate

SHA = '592f3c2eb3b684e9c15d53c35d72cef057f36ef1'

def run(**changes):
    rec = dict(id=52499698827, run_number=1741, run_attempt=1, head_sha=SHA, head_branch='main',
               event='push', workflow_id=437240936, status='completed', conclusion='success')
    rec.update(changes)
    return rec

def pages(key, rows):
    return [{key: rows, 'total_count': len(rows)}]

def jobs():
    return [dict(id=i, name=name, conclusion=conclusion, status='completed',
                 run_id=52499698827, run_attempt=1, head_sha=SHA)
            for i, (name, conclusion) in enumerate(gate.EXPECTED_JOBS.items(), 1)]

class CIAdmission(unittest.TestCase):
    def test_expected_main_push_success(self):
        self.assertEqual(gate.latest_success(pages('workflow_runs',[run()]), SHA),(52499698827,1))
        gate.verify_jobs(pages('jobs',jobs()),SHA,52499698827,1)
        gate.verify_run(run(),SHA,52499698827,1)
    def test_reject_latest_failed_even_with_prior_success(self):
        with self.assertRaises(ValueError):
            gate.latest_success(pages('workflow_runs',[run(),run(id=7,run_number=1742,conclusion='failure')]), SHA)
    def test_reject_incomplete_latest(self):
        with self.assertRaises(ValueError):
            gate.latest_success(pages('workflow_runs',[run(status='in_progress',conclusion=None)]), SHA)
    def test_reject_wrong_branch_event_head_workflow(self):
        for change in [dict(head_branch='feature'),dict(event='pull_request'),dict(head_sha='0'*40),dict(workflow_id=1)]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                gate.latest_success(pages('workflow_runs',[run(**change)]), SHA)
    def test_reject_empty_or_incomplete_api_response(self):
        for payload in [[],[{'total_count':2,'workflow_runs':[run()]}],pages('workflow_runs',[])]:
            with self.subTest(payload=payload),self.assertRaises(ValueError):
                gate.latest_success(payload,SHA)
    def test_reject_missing_failed_skipped_and_duplicate_jobs(self):
        for mutate in [lambda j:j.pop(),lambda j:j[0].update(conclusion='failure'),
                       lambda j:j[0].update(conclusion='skipped'),
                       lambda j:j[0].update(name=j[1]['name']),
                       lambda j:j[0].update(run_attempt=2),
                       lambda j:j[0].update(head_sha='0'*40)]:
            j=jobs()
            mutate(j)
            with self.assertRaises(ValueError):
                gate.verify_jobs(pages('jobs',j),SHA,52499698827,1)
    def test_reject_new_successful_independent_run_after_jobs_verified(self):
        from unittest.mock import patch
        # main() uses the exact refreshed API list, not just the old run.
        # A valid old run cannot attest to its replacement.
        body = gate.json.dumps(pages("workflow_runs", [run(), run(id=9, run_number=1742)]))
        with patch.object(gate.Path, "read_text", return_value=body):
            with self.assertRaises(ValueError):
                gate.main(["same-latest", "fixture.json", SHA, "52499698827", "1"])
            gate.main(["same-latest", "fixture.json", SHA, "9", "1"])

    def test_reject_new_rerun_after_jobs_verified(self):
        with self.assertRaises(ValueError):
            gate.verify_run(run(run_attempt=2),SHA,52499698827,1)


if __name__=='__main__':unittest.main(verbosity=2)
