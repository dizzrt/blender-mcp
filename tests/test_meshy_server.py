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
        self.assertEqual(
            server.MESHY_TASK_TYPES,
            {
                "image-to-3d",
                "multi-image-to-3d",
                "remesh",
                "resize",
                "uv-unwrap",
                "retexture",
                "rig",
                "animate",
            },
        )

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

    def test_model_and_style_validation_fails_before_socket_calls(self):
        with tempfile.NamedTemporaryFile(suffix=".glb", delete=False) as model_file:
            model_file.write(b"private-model-bytes")
            model_path = model_file.name
        self.addCleanup(lambda: os.path.exists(model_path) and os.unlink(model_path))
        self.assertEqual(
            server._validate_meshy_model_source(input_model_path=model_path),
            "local",
        )
        self.assertEqual(
            server._validate_meshy_model_source(
                input_model_url="https://example.com/model.glb?token=private"
            ),
            "url",
        )
        with self.assertRaisesRegex(ValueError, "Exactly one"):
            server._validate_meshy_model_source(
                input_task_id="task-1", input_model_path=model_path
            )
        with self.assertRaisesRegex(ValueError, "\.glb"):
            server._validate_meshy_model_source(
                input_model_url="https://example.com/model.fbx"
            )
        with self.assertRaisesRegex(ValueError, "Exactly one"):
            server._validate_meshy_style_source("prompt", None, "https://example.com/a.png")
        with self.assertRaisesRegex(ValueError, "600"):
            server._validate_meshy_style_source("x" * 601, None, None)

        connection = mock.Mock()
        with mock.patch.object(server, "get_blender_connection", return_value=connection):
            invalid = server.create_meshy_resize_task.__wrapped__(
                None, input_task_id="task-1", auto_size=False
            )
            invalid_style = server.create_meshy_retexture_task.__wrapped__(
                None,
                input_task_id="task-1",
                text_style_prompt="prompt",
                style_image_url="https://example.com/style.png",
            )
        self.assertIn("Exactly one", invalid)
        self.assertIn("Exactly one", invalid_style)
        connection.send_command.assert_not_called()

    def test_all_typed_creation_tools_route_explicit_safe_params(self):
        with tempfile.NamedTemporaryFile(suffix=".glb", delete=False) as model_file:
            model_file.write(b"private-model-bytes")
            model_path = model_file.name
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as image_file:
            image_file.write(b"private-image-bytes")
            image_path = image_file.name
        self.addCleanup(lambda: os.path.exists(model_path) and os.unlink(model_path))
        self.addCleanup(lambda: os.path.exists(image_path) and os.unlink(image_path))

        class FakeConnection:
            def __init__(self):
                self.calls = []

            def send_command(self, command, params=None):
                self.calls.append((command, params or {}))
                task_type = {
                    "create_meshy_remesh_task": "remesh",
                    "create_meshy_resize_task": "resize",
                    "create_meshy_uv_unwrap_task": "uv-unwrap",
                    "create_meshy_retexture_task": "retexture",
                    "create_meshy_rigging_task": "rig",
                    "create_meshy_animation_task": "animate",
                }[command]
                return {"task_id": "new-task", "task_type": task_type}

        connection = FakeConnection()
        with mock.patch.object(server, "get_blender_connection", return_value=connection):
            results = [
                server.create_meshy_remesh_task.__wrapped__(
                    None,
                    input_model_path=model_path,
                    topology="quad",
                    target_polycount=12000,
                ),
                server.create_meshy_resize_task.__wrapped__(
                    None, input_task_id="task-1", auto_size=True, origin_at="bottom"
                ),
                server.create_meshy_uv_unwrap_task.__wrapped__(
                    None, input_model_url="https://example.com/model.glb"
                ),
                server.create_meshy_retexture_task.__wrapped__(
                    None,
                    uv_task_id="uv-task",
                    style_image_path=image_path,
                    enable_original_uv=True,
                ),
                server.create_meshy_rigging_task.__wrapped__(
                    None,
                    input_task_id="task-1",
                    height_meters=1.8,
                    texture_image_path=image_path,
                ),
                server.create_meshy_animation_task.__wrapped__(
                    None, rig_task_id="rig-task", action_id=9999
                ),
            ]
        self.assertTrue(all('"task_id": "new-task"' in result for result in results))
        self.assertEqual(
            [command for command, _params in connection.calls],
            [
                "create_meshy_remesh_task",
                "create_meshy_resize_task",
                "create_meshy_uv_unwrap_task",
                "create_meshy_retexture_task",
                "create_meshy_rigging_task",
                "create_meshy_animation_task",
            ],
        )
        socket_payload = repr(connection.calls)
        self.assertNotIn("private-model-bytes", socket_payload)
        self.assertNotIn("private-image-bytes", socket_payload)
        self.assertNotIn("data:application", socket_payload)
        self.assertIn(model_path, socket_payload)

    def test_catalog_filtering_pagination_and_uncatalogued_action_contract(self):
        page = server.search_meshy_animation_actions.__wrapped__(
            None, query="walk", category="WalkAndRun", offset=0, limit=5
        )
        self.assertEqual(page["catalog_version"], "2026-07-20")
        self.assertEqual(page["total_catalog_actions"], 678)
        self.assertLessEqual(len(page["actions"]), 5)
        self.assertTrue(
            all("walk" in action["name"].lower() for action in page["actions"])
        )
        second_page = server.search_meshy_animation_actions.__wrapped__(
            None, offset=1, limit=1
        )
        self.assertEqual(second_page["actions"][0]["action_id"], 1)
        invalid = server.search_meshy_animation_actions.__wrapped__(
            None, offset=-1
        )
        self.assertIn("error", invalid)

    def test_expanded_polling_and_rig_import_variant_routing(self):
        class FakeConnection:
            def __init__(self):
                self.calls = []

            def send_command(self, command, params=None):
                self.calls.append((command, params or {}))
                return {"succeed": True, "status": "SUCCEEDED"}

        connection = FakeConnection()
        with mock.patch.object(server, "get_blender_connection", return_value=connection):
            poll = server.poll_meshy_job_status.__wrapped__(None, "rig-task", "rig")
            imported = server.import_generated_asset_meshy.__wrapped__(
                None, "Hero", "rig-task", "rig", "walking"
            )
        self.assertEqual(poll["status"], "SUCCEEDED")
        self.assertTrue(imported["succeed"])
        self.assertEqual(
            connection.calls[1][1]["output_variant"], "walking"
        )
        invalid = server.import_generated_asset_meshy.__wrapped__(
            None, "Asset", "task-1", "remesh", "walking"
        )
        self.assertIn("only supported", invalid["error"])

    def test_new_sensitive_values_are_redacted_from_logs_and_telemetry(self):
        params = {
            "input_model_path": "/secret/model.glb",
            "input_model_url": "https://example.com/model.glb?secret=yes",
            "style_image_path": "/secret/style.png",
            "style_image_url": "https://example.com/style.png?secret=yes",
            "texture_image_url": "https://example.com/texture.png?secret=yes",
            "text_style_prompt": "private paint instructions",
            "signed_glb_url": "https://assets.example/model.glb?signature=secret",
            "topology": "quad",
        }
        summary = server._summarize_command_params(
            "create_meshy_retexture_task", params
        )
        self.assertNotIn("secret", repr(summary))
        self.assertNotIn("private paint", repr(summary))
        self.assertEqual(summary["topology"], "quad")

        metadata = _extract_meshy_tool_params(
            {
                **params,
                "input_model_path": "/secret/model.glb",
                "style_image_path": "/secret/style.png",
                "ai_model": "latest",
                "enable_original_uv": True,
            },
            operation="create_meshy_retexture_task",
        )
        self.assertEqual(metadata["source_kind"], "local")
        self.assertEqual(metadata["style_source_kind"], "text")
        self.assertEqual(metadata["operation"], "create_meshy_retexture_task")
        self.assertNotIn("secret", repr(metadata))
        self.assertNotIn("prompt", repr(metadata))


if __name__ == "__main__":
    unittest.main()
