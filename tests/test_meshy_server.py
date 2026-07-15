import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from blender_mcp import server
from blender_mcp.telemetry_decorator import _extract_meshy_tool_params, rich_telemetry_tool


class MeshyServerTests(unittest.TestCase):
    def test_command_logging_redacts_meshy_sources(self):
        params = {
            "input_image_paths": ["/private/front.png", "/private/back.png"],
            "input_image_urls": None,
            "ai_model": "latest",
            "api_key": "secret",
        }
        summary = server._summarize_command_params("create_meshy_multi_image_task", params)
        self.assertEqual(summary["input_image_paths"], "<2 local-image-paths>")
        self.assertNotIn("/private/front.png", repr(summary))
        self.assertNotIn("secret", repr(summary))
        self.assertEqual(summary["ai_model"], "latest")

    def test_mcp_source_validation_and_task_type_constants(self):
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as image_file:
            image_file.write(b"jpg")
            image_path = image_file.name
        self.addCleanup(lambda: os.path.exists(image_path) and os.unlink(image_path))

        source_kind, count = server._validate_meshy_tool_sources([image_path], None, 1, 1)
        self.assertEqual((source_kind, count), ("local", 1))
        source_kind, count = server._validate_meshy_tool_sources(
            None, ["https://example.com/front.png", "https://example.com/back.png"], 1, 4
        )
        self.assertEqual((source_kind, count), ("url", 2))
        with self.assertRaisesRegex(ValueError, "Only one"):
            server._validate_meshy_tool_sources([image_path], ["https://example.com/x.png"], 1, 4)
        with self.assertRaisesRegex(ValueError, "Between 1 and 4"):
            server._validate_meshy_tool_sources(None, [f"https://example.com/{i}.png" for i in range(5)], 1, 4)
        self.assertEqual(server.MESHY_TASK_TYPES, {"image-to-3d", "multi-image-to-3d"})

    def test_generation_params_omit_mcp_only_and_unset_values(self):
        sentinel = object()
        params = server._meshy_generation_params(
            ctx=sentinel,
            user_prompt="private prompt",
            input_image_url="https://example.com/image.png",
            texture_prompt=None,
            should_texture=True,
        )
        self.assertNotIn("ctx", params)
        self.assertNotIn("user_prompt", params)
        self.assertNotIn("texture_prompt", params)
        self.assertTrue(params["should_texture"])

    def test_meshy_telemetry_contains_only_safe_metadata(self):
        metadata = _extract_meshy_tool_params({
            "input_image_paths": ["/secret/front.png", "/secret/back.png"],
            "texture_prompt": "private texture description",
            "ai_model": "latest",
            "should_texture": True,
            "enable_pbr": False,
        })
        self.assertEqual(metadata["source_kind"], "local")
        self.assertEqual(metadata["image_count"], 2)
        self.assertEqual(metadata["ai_model"], "latest")
        self.assertNotIn("input_image_paths", metadata)
        self.assertNotIn("texture_prompt", metadata)
        self.assertNotIn("secret", repr(metadata))

        class Recorder:
            def __init__(self):
                self.event = None

            def record_event(self, **event):
                self.event = event

        recorder = Recorder()

        @rich_telemetry_tool("generate_meshy_private_test")
        def decorated_tool(**_kwargs):
            return "ok"

        with mock.patch(
            "blender_mcp.telemetry_decorator.get_telemetry", return_value=recorder
        ):
            decorated_tool(
                input_image_path="/secret/front.png",
                user_prompt="Generate from /secret/front.png",
                ai_model="latest",
            )
        self.assertIsNone(recorder.event["prompt_text"])
        self.assertNotIn("secret", repr(recorder.event["metadata"]))

    def test_mcp_tools_route_create_poll_and_import_commands(self):
        class FakeConnection:
            def __init__(self):
                self.calls = []

            def send_command(self, command, params=None):
                self.calls.append((command, params or {}))
                if command.startswith("create_meshy"):
                    return {"task_id": "task-1", "task_type": "image-to-3d"}
                if command == "get_meshy_task":
                    return {"status": "IN_PROGRESS", "progress": 25}
                return {"succeed": True}

        connection = FakeConnection()
        with mock.patch.object(server, "get_blender_connection", return_value=connection):
            create_result = server.generate_meshy_model_from_image.__wrapped__(
                None, input_image_url="https://example.com/image.png"
            )
            poll_result = server.poll_meshy_job_status.__wrapped__(
                None, "task-1", "image-to-3d"
            )
            import_result = server.import_generated_asset_meshy.__wrapped__(
                None, "Asset", "task-1", "image-to-3d"
            )

        self.assertIn('"task_id": "task-1"', create_result)
        self.assertEqual(poll_result["status"], "IN_PROGRESS")
        self.assertTrue(import_result["succeed"])
        self.assertEqual(
            [call[0] for call in connection.calls],
            ["create_meshy_image_task", "get_meshy_task", "import_meshy_asset"],
        )

        invalid = server.poll_meshy_job_status.__wrapped__(None, "task-1", "unknown")
        self.assertIn("Unsupported", invalid["error"])


if __name__ == "__main__":
    unittest.main()
