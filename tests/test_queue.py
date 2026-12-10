import http.client
import http.server
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

# Add backend and tests directory to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "features" / "deployment" / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import deploy_queue
from deploy_queue.engine import (
    _reset_queue_state_for_testing,
    add_to_queue,
    clear_queue,
    get_queue_status,
    pause_queue,
    remove_from_queue,
    reorder_queue,
    retry_queue_item,
)
import config
import jobs
import router
import server
from _isolation import isolate_dashboard_config, restore_dashboard_config


def setUpModule():
    isolate_dashboard_config()


def tearDownModule():
    restore_dashboard_config()


class TestDeploymentQueue(unittest.TestCase):

    def setUp(self):
        _reset_queue_state_for_testing()

    def tearDown(self):
        _reset_queue_state_for_testing()

    def test_router_exports(self):
        self.assertTrue(callable(router.get_queue_status))
        self.assertTrue(callable(router.add_to_queue))
        self.assertTrue(callable(router.remove_from_queue))
        self.assertTrue(callable(router.reorder_queue))
        self.assertTrue(callable(router.clear_queue))
        self.assertTrue(callable(router.pause_queue))
        self.assertTrue(callable(router.resume_queue))
        self.assertTrue(callable(router.stop_current_queue_item))
        self.assertTrue(callable(router.retry_queue_item))

    def test_initial_queue_status(self):
        st = get_queue_status()
        self.assertTrue(st["success"])
        self.assertEqual(len(st["queue"]), 0)
        self.assertIsNone(st["activeItem"])
        self.assertFalse(st["isPaused"])
        self.assertEqual(st["counts"]["total"], 0)

    def test_add_to_queue_invalid_app(self):
        res = add_to_queue(app="../bad_app!", command="build_apk")
        self.assertFalse(res["success"])
        self.assertIn("Invalid app ID", res["error"])

    @patch("commands.get_commands")
    def test_add_and_remove_from_queue(self, mock_cmds):
        mock_cmds.return_value = {
            "commands": [
                {"key": "build_apk", "templateId": "build_apk", "flavor": "prod", "title": "Build APK"}
            ]
        }
        pause_queue()  # Pause to avoid background execution
        res = add_to_queue(app="test_app", command="build_apk", template_id="build_apk", flavor="prod")
        self.assertTrue(res["success"])
        item = res["item"]
        self.assertEqual(item["app"], "test_app")
        self.assertEqual(item["status"], "pending")
        self.assertEqual(item["flavor"], "prod")

        st = get_queue_status()
        self.assertEqual(len(st["queue"]), 1)
        self.assertEqual(st["counts"]["pending"], 1)

        # Remove item
        rem_res = remove_from_queue(item["id"])
        self.assertTrue(rem_res["success"])
        st_after = get_queue_status()
        self.assertEqual(len(st_after["queue"]), 0)

    @patch("commands._is_prod_store_deploy", return_value=True)
    @patch("commands.get_commands")
    def test_add_prod_store_deploy_needs_confirmation(self, mock_cmds, _prod):
        mock_cmds.return_value = {
            "commands": [
                {"key": "deploy_aab", "templateId": "deploy_aab", "flavor": "prod", "title": "Deploy AAB"}
            ]
        }
        pause_queue()
        res = add_to_queue(app="test_app", command="deploy_aab", template_id="deploy_aab", flavor="prod")
        self.assertFalse(res["success"])
        self.assertTrue(res["needsConfirmation"])
        self.assertEqual(len(get_queue_status()["queue"]), 0)

        res = add_to_queue(app="test_app", command="deploy_aab", template_id="deploy_aab",
                           flavor="prod", confirmed=True)
        self.assertTrue(res["success"])

    @patch("pipelines.resolve_pipeline")
    def test_add_confirmation_pipeline_needs_confirmation(self, mock_resolve):
        mock_resolve.return_value = {"success": True, "name": "Ship", "needsConfirmation": True}
        pause_queue()
        res = add_to_queue(app="test_app", command="ship", item_type="pipeline")
        self.assertFalse(res["success"])
        self.assertTrue(res["needsConfirmation"])
        res = add_to_queue(app="test_app", command="ship", item_type="pipeline", confirmed=True)
        self.assertTrue(res["success"])

    @patch("commands.get_commands")
    def test_reorder_queue(self, mock_cmds):
        mock_cmds.return_value = {
            "commands": [
                {"key": "build_apk", "templateId": "build_apk", "flavor": "prod", "title": "Build APK"},
                {"key": "build_aab", "templateId": "build_aab", "flavor": "prod", "title": "Build AAB"},
            ]
        }
        pause_queue()

        res1 = add_to_queue(app="app_a", command="build_apk", template_id="build_apk")
        res2 = add_to_queue(app="app_b", command="build_aab", template_id="build_aab")
        id1 = res1["item"]["id"]
        id2 = res2["item"]["id"]

        st = get_queue_status()
        self.assertEqual([i["id"] for i in st["queue"]], [id1, id2])

        # Reverse order
        reorder_res = reorder_queue([id2, id1])
        self.assertTrue(reorder_res["success"])
        st2 = get_queue_status()
        self.assertEqual([i["id"] for i in st2["queue"]], [id2, id1])

    @patch("commands.get_commands")
    def test_clear_queue(self, mock_cmds):
        mock_cmds.return_value = {
            "commands": [
                {"key": "build_apk", "templateId": "build_apk", "flavor": "prod", "title": "Build APK"}
            ]
        }
        pause_queue()
        add_to_queue(app="app_a", command="build_apk", template_id="build_apk")
        add_to_queue(app="app_b", command="build_apk", template_id="build_apk")

        self.assertEqual(get_queue_status()["counts"]["pending"], 2)
        clr = clear_queue(clear_all=False)
        self.assertTrue(clr["success"])
        self.assertEqual(get_queue_status()["counts"]["pending"], 0)

    def _run_queue(self, jobs_by_id, exec_ids, items=("app_a", "app_b")):
        """Queue items against the real jobs.get_job, with finished jobs in jobs._JOBS."""
        cmds = {"commands": [{"key": "build_apk", "templateId": "build_apk", "flavor": "prod",
                              "title": "Build APK", "runner": "custom"}]}
        for jid, job in jobs_by_id.items():
            jobs._JOBS[jid] = {"id": jid, "return_code": 0, "output": "", "error": "", **job}
        self.addCleanup(lambda: [jobs._JOBS.pop(j, None) for j in jobs_by_id])
        results = [{"success": True, "jobId": j} for j in exec_ids]
        with patch("commands.get_commands", return_value=cmds), \
             patch("jobs.execute_command", side_effect=results) as mock_exec, \
             patch("deploy_queue.engine.POLL_SECONDS", 0.01):
            pause_queue()
            for app in items:
                self.assertTrue(add_to_queue(app=app, command="build_apk", template_id="build_apk")["success"])
            deploy_queue.engine.resume_queue()
            for _ in range(200):
                st = get_queue_status()
                if st["counts"]["pending"] == 0 and st["counts"]["running"] == 0:
                    break
                if st["isPaused"] and st["counts"]["running"] == 0:
                    break
                time.sleep(0.02)
            return get_queue_status(), mock_exec

    def test_sequential_execution(self):
        # Regression: the worker read get_job()["status"] instead of get_job()["job"]["status"]
        # and never finished an item.
        st, mock_exec = self._run_queue(
            {"job_1": {"status": "success"}, "job_2": {"status": "success"}}, ["job_1", "job_2"])
        self.assertEqual(st["counts"]["completed"], 2)
        self.assertEqual([it["jobId"] for it in st["queue"]], ["job_1", "job_2"])
        self.assertEqual([c.kwargs["app"] for c in mock_exec.call_args_list], ["app_a", "app_b"])
        self.assertIsNone(st["activeItem"])

    def test_failed_job_pauses_queue(self):
        st, mock_exec = self._run_queue(
            {"job_1": {"status": "error", "return_code": 2, "error": "Gradle failed"}}, ["job_1"])
        self.assertEqual([it["status"] for it in st["queue"]], ["failed", "pending"])
        self.assertEqual(st["queue"][0]["error"], "Gradle failed")
        self.assertEqual(st["queue"][0]["returnCode"], 2)
        self.assertTrue(st["isPaused"])
        self.assertEqual(mock_exec.call_count, 1)

    def test_item_follows_auto_release_chain(self):
        st, _ = self._run_queue({
            "job_up": {"status": "success", "chainedJobId": "job_rel"},
            "job_rel": {"status": "error", "error": "tag exists"},
        }, ["job_up"], items=("app_a",))
        item = st["queue"][0]
        self.assertEqual(item["status"], "failed")
        self.assertEqual(item["jobId"], "job_rel")
        self.assertEqual(item["error"], "tag exists")

    def test_missing_job_fails_item_instead_of_hanging(self):
        st, _ = self._run_queue({}, ["job_gone"], items=("app_a",))
        self.assertEqual(st["queue"][0]["status"], "failed")
        self.assertIn("not found", st["queue"][0]["error"].lower())

    def test_pipeline_item_completes(self):
        import pipelines.engine as pipe_engine
        pipe_engine._PIPELINE_RUNS["run_1"] = {"id": "run_1", "status": "success"}
        self.addCleanup(pipe_engine._PIPELINE_RUNS.pop, "run_1", None)
        with patch("pipelines.resolve_pipeline", return_value={"success": True, "name": "Ship"}), \
             patch("pipelines.run_pipeline", return_value={"success": True, "runId": "run_1"}), \
             patch("deploy_queue.engine.POLL_SECONDS", 0.01):
            self.assertTrue(add_to_queue(app="app_a", command="ship", item_type="pipeline")["success"])
            for _ in range(200):
                if get_queue_status()["counts"]["completed"]:
                    break
                time.sleep(0.02)
        self.assertEqual(get_queue_status()["queue"][0]["status"], "completed")

    @patch("commands.get_commands")
    def test_queue_keeps_github_actions_runner_for_android(self, mock_cmds):
        mock_cmds.return_value = {"commands": [
            {"key": "k1", "templateId": "build_apk", "flavor": "prod", "platform": "android", "runner": "custom"},
            {"key": "k2", "templateId": "build_ipa", "flavor": "prod", "platform": "ios", "runner": "custom"},
        ]}
        pause_queue()
        apk = add_to_queue(app="a", command="", template_id="build_apk", runner="github_actions")
        ipa = add_to_queue(app="a", command="", template_id="build_ipa", runner="github_actions")
        self.assertEqual(apk["item"]["runner"], "github_actions")
        self.assertEqual(ipa["item"]["runner"], "custom")

    @patch("commands.get_commands")
    def test_retry_rejects_running_and_pending_items(self, mock_cmds):
        mock_cmds.return_value = {"commands": [
            {"key": "build_apk", "templateId": "build_apk", "flavor": "prod", "runner": "custom"}]}
        pause_queue()
        item_id = add_to_queue(app="a", command="build_apk", template_id="build_apk")["item"]["id"]
        self.assertFalse(retry_queue_item(item_id)["success"])
        with deploy_queue.engine._QUEUE_LOCK:
            deploy_queue.engine._QUEUE_ITEMS[0]["status"] = "running"
        res = retry_queue_item(item_id)
        self.assertFalse(res["success"])
        self.assertIn("running", res["error"])

    @patch("commands.get_commands")
    def test_retry_failed_item(self, mock_cmds):
        mock_cmds.return_value = {
            "commands": [
                {"key": "build_apk", "templateId": "build_apk", "flavor": "prod", "title": "Build APK"}
            ]
        }
        pause_queue()
        res = add_to_queue(app="app_a", command="build_apk", template_id="build_apk")
        item_id = res["item"]["id"]

        # Simulate failure
        with deploy_queue.engine._QUEUE_LOCK:
            deploy_queue.engine._QUEUE_ITEMS[0]["status"] = "failed"
            deploy_queue.engine._QUEUE_ITEMS[0]["error"] = "Gradle syntax error"

        self.assertEqual(get_queue_status()["counts"]["failed"], 1)

        # Retry item
        retry_res = retry_queue_item(item_id)
        self.assertTrue(retry_res["success"])
        st = get_queue_status()
        self.assertEqual(st["counts"]["pending"], 1)
        self.assertEqual(st["counts"]["failed"], 0)

    @patch("commands.get_commands")
    def test_multi_workspace_queue(self, mock_cmds):
        from config import set_request_workspace, reset_request_workspace
        mock_cmds.return_value = {
            "commands": [
                {"key": "build_apk", "templateId": "build_apk", "flavor": "prod", "title": "Build APK"}
            ]
        }
        pause_queue()

        ws1 = Path("/tmp/mock_ws_1")
        ws2 = Path("/tmp/mock_ws_2")

        t1 = set_request_workspace(ws1)
        try:
            res1 = add_to_queue(app="app_ws1", command="build_apk", template_id="build_apk")
            self.assertTrue(res1["success"])
            self.assertEqual(res1["item"]["workspace"], str(ws1.resolve()))
        finally:
            reset_request_workspace(t1)

        t2 = set_request_workspace(ws2)
        try:
            res2 = add_to_queue(app="app_ws2", command="build_apk", template_id="build_apk")
            self.assertTrue(res2["success"])
            self.assertEqual(res2["item"]["workspace"], str(ws2.resolve()))
        finally:
            reset_request_workspace(t2)

        st = get_queue_status()
        self.assertEqual(len(st["queue"]), 2)
        self.assertEqual(st["queue"][0]["workspace"], str(ws1.resolve()))
        self.assertEqual(st["queue"][1]["workspace"], str(ws2.resolve()))


class TestQueueStorage(unittest.TestCase):

    def test_global_file_follows_patched_home(self):
        # Regression: the path was computed at import, so tests wrote to the real ~/.config.
        from deploy_queue.storage import get_global_queue_file
        self.assertTrue(str(get_global_queue_file()).startswith(str(Path.home())))
        self.assertNotEqual(Path.home(), Path(os.path.expanduser("~")))

    def test_restart_with_pending_items_starts_paused(self):
        from deploy_queue.storage import save_queue
        save_queue([{"id": "old", "app": "a", "status": "pending"},
                    {"id": "run", "app": "a", "status": "running"}])
        with deploy_queue.engine._QUEUE_LOCK:
            deploy_queue.engine._QUEUE_INITIALIZED = False
        try:
            st = get_queue_status()
            self.assertTrue(st["isPaused"])
            self.assertEqual([i["status"] for i in st["queue"]], ["pending", "failed"])
        finally:
            _reset_queue_state_for_testing()
            save_queue([])

    def test_each_project_gets_only_its_items(self):
        from deploy_queue.storage import save_queue
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            pa, pb = Path(a).resolve(), Path(b).resolve()
            save_queue([
                {"id": "1", "status": "pending", "workspace": str(pa)},
                {"id": "2", "status": "pending", "workspace": str(pb)},
            ], ws_root=pa)
            def read(p):
                return [i["id"] for i in json.loads((p / ".dev-dashboard" / "deployment_queue.json").read_text())]
            self.assertEqual(read(pa), ["1"])
            self.assertEqual(read(pb), ["2"])


class TestAutoReleaseChain(unittest.TestCase):
    """An upload with auto-release must end, hand the app lock to the release job,
    and the release job must release it."""

    def setUp(self):
        self.ws = str(config.get_workspace_root().resolve())
        self.lock_key = f"{self.ws}:chain_app"

    def tearDown(self):
        with jobs._JOBS_LOCK:
            jobs._APP_LOCKS.pop(self.lock_key, None)
            jobs._APP_LOCKS.pop("chain_app", None)
            jobs._JOBS.pop("job_parent", None)

    def _parent(self):
        with jobs._JOBS_LOCK:
            jobs._JOBS["job_parent"] = {"id": "job_parent", "status": "chaining", "app": "chain_app",
                                        "workspace": self.ws, "output": "", "error": ""}
            jobs._APP_LOCKS[self.lock_key] = {"job_id": "job_parent", "app": "chain_app"}

    @patch("jobs._record_history_entry")
    @patch("jobs.execute_command", return_value={"success": True, "jobId": "job_child"})
    @patch("jobs.get_commands", return_value={"commands": [{"templateId": "release_push", "key": "k"}]})
    def test_parent_ends_success_with_chained_job_id(self, _cmds, mock_exec, mock_hist):
        self._parent()
        jobs._trigger_chained_release("chain_app", "prod", "release_push", "job_parent")
        job = jobs.get_job("job_parent")["job"]
        self.assertEqual(job["status"], "success")
        self.assertEqual(job["chainedJobId"], "job_child")
        self.assertTrue(mock_exec.call_args.kwargs["_chain_child"])
        self.assertIn(self.lock_key, jobs._APP_LOCKS)  # now owned by the release job
        mock_hist.assert_called_once_with("job_parent", chained_job_id="job_child")

    @patch("jobs._record_history_entry")
    @patch("jobs.execute_command", return_value={"success": False, "error": "boom"})
    @patch("jobs.get_commands", return_value={"commands": [{"templateId": "release_push", "key": "k"}]})
    def test_release_that_cannot_start_releases_the_lock(self, _cmds, _exec, _hist):
        self._parent()
        jobs._trigger_chained_release("chain_app", "prod", "release_push", "job_parent")
        job = jobs.get_job("job_parent")["job"]
        self.assertEqual(job["status"], "success")
        self.assertNotIn("chainedJobId", job)
        self.assertIn("boom", job["error"])
        self.assertNotIn(self.lock_key, jobs._APP_LOCKS)

    def _run(self, **kwargs):
        with jobs._JOBS_LOCK:
            jobs._APP_LOCKS[self.lock_key] = {"job_id": "job_parent", "app": "chain_app"}
        res = jobs.execute_command(app="chain_app", command="true", runner="custom",
                                   _assume_app_lock_held=True, chained_parent_id="job_parent", **kwargs)
        self.assertTrue(res["success"], res)
        for _ in range(100):
            job = jobs.get_job(res["jobId"])["job"]
            if job["status"] not in ("running", "stopping"):
                break
            time.sleep(0.05)
        time.sleep(0.1)
        return job

    def test_release_job_releases_the_app_lock(self):
        job = self._run(_chain_child=True)
        self.assertEqual(job["status"], "success")
        self.assertFalse(job["is_pipeline_step"])
        self.assertNotIn(self.lock_key, jobs._APP_LOCKS)

    def test_pipeline_step_keeps_the_pipeline_lock(self):
        job = self._run()
        self.assertTrue(job["is_pipeline_step"])
        self.assertIn(self.lock_key, jobs._APP_LOCKS)


class TestResolveRunner(unittest.TestCase):

    def test_cloud_runner_only_for_android_builds(self):
        from commands import resolve_runner
        apk = {"templateId": "build_apk", "platform": "android", "runner": "custom"}
        ipa = {"templateId": "build_ipa", "platform": "ios", "runner": "custom"}
        self.assertEqual(resolve_runner(apk, "github_actions"), "github_actions")
        self.assertEqual(resolve_runner(apk, "make"), "custom")
        self.assertEqual(resolve_runner(ipa, "github_actions"), "custom")


class TestQueueServerEndpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _reset_queue_state_for_testing()
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), server.DeploymentHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=1.0)
        _reset_queue_state_for_testing()

    def setUp(self):
        _reset_queue_state_for_testing()

    def _headers(self):
        token = server._get_auth_token()
        return {"X-API-Token": token, "Content-Type": "application/json"}

    def test_queue_http_endpoints(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port)
        # GET /api/deployment/queue
        conn.request("GET", "/api/deployment/queue", headers=self._headers())
        res = conn.getresponse()
        self.assertEqual(res.status, 200)
        data = json.loads(res.read().decode())
        self.assertTrue(data["success"])
        self.assertEqual(len(data["queue"]), 0)

        # POST /api/deployment/queue/pause
        conn.request("POST", "/api/deployment/queue/pause", body=json.dumps({}), headers=self._headers())
        res = conn.getresponse()
        self.assertEqual(res.status, 200)
        p_data = json.loads(res.read().decode())
        self.assertTrue(p_data["isPaused"])

        # POST /api/deployment/queue/resume
        conn.request("POST", "/api/deployment/queue/resume", body=json.dumps({}), headers=self._headers())
        res = conn.getresponse()
        self.assertEqual(res.status, 200)
        r_data = json.loads(res.read().decode())
        self.assertFalse(r_data["isPaused"])


if __name__ == "__main__":
    unittest.main()
