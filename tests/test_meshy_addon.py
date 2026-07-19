import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


class FakeVector:
    def __init__(self, values):
        self.x, self.y, self.z = values


class FakeMatrix:
    def __matmul__(self, vector):
        return FakeVector((vector.x, vector.y, vector.z))

    def copy(self):
        return FakeMatrix()


class FakeObject:
    def __init__(self, name, object_type="MESH", parent=None, minimum=(0, 0, 0), maximum=(1, 1, 1)):
        self.name = name
        self.type = object_type
        self.parent = parent
        self.children = []
        if parent is not None:
            parent.children.append(self)
        self.location = FakeVector((0, 0, 0))
        self.rotation_euler = FakeVector((0, 0, 0))
        self.scale = FakeVector((1, 1, 1))
        self.matrix_world = FakeMatrix()
        self.modifiers = []
        self.animation_data = None
        self.data = None
        min_x, min_y, min_z = minimum
        max_x, max_y, max_z = maximum
        self.bound_box = [
            (min_x, min_y, min_z),
            (min_x, min_y, max_z),
            (min_x, max_y, min_z),
            (min_x, max_y, max_z),
            (max_x, min_y, min_z),
            (max_x, min_y, max_z),
            (max_x, max_y, min_z),
            (max_x, max_y, max_z),
        ]


class FakeObjectStore(list):
    def new(self, name, _data):
        obj = FakeObject(name, object_type="EMPTY")
        self.append(obj)
        return obj


class FakeAction:
    def __init__(self, name, frame_range=(1.0, 30.0)):
        self.name = name
        self.frame_range = frame_range


class FakeResponse:
    def __init__(self, status_code=200, payload=None, chunks=None, malformed=False):
        self.status_code = status_code
        self.payload = payload if payload is not None else {}
        self.chunks = chunks if chunks is not None else [b"glb"]
        self.malformed = malformed

    def json(self):
        if self.malformed:
            raise ValueError("malformed")
        return self.payload

    def iter_content(self, chunk_size=8192):
        del chunk_size
        yield from self.chunks


def load_addon_module():
    props = types.ModuleType("bpy.props")
    for prop_name in ("StringProperty", "IntProperty", "BoolProperty", "EnumProperty", "FloatProperty"):
        setattr(props, prop_name, lambda **_kwargs: None)

    bpy = types.ModuleType("bpy")
    bpy.props = props
    bpy.types = types.SimpleNamespace(
        AddonPreferences=type("AddonPreferences", (), {}),
        Panel=type("Panel", (), {}),
        Operator=type("Operator", (), {}),
        Scene=type("Scene", (), {}),
    )
    bpy.context = types.SimpleNamespace(
        scene=types.SimpleNamespace(blendermcp_use_meshy=True),
        preferences=types.SimpleNamespace(addons={}),
        view_layer=types.SimpleNamespace(update=lambda: None),
        collection=types.SimpleNamespace(objects=types.SimpleNamespace(link=lambda _obj: None)),
    )
    bpy.data = types.SimpleNamespace(objects=FakeObjectStore(), actions=[])
    bpy.ops = types.SimpleNamespace(import_scene=types.SimpleNamespace(gltf=lambda filepath: None))
    bpy.app = types.SimpleNamespace(
        background=False,
        version=(4, 0, 0),
        timers=types.SimpleNamespace(register=lambda *args, **kwargs: None),
    )
    bpy.utils = types.SimpleNamespace(register_class=lambda _cls: None, unregister_class=lambda _cls: None)

    mathutils = types.ModuleType("mathutils")
    mathutils.Vector = FakeVector

    requests_module = types.ModuleType("requests")

    class RequestException(Exception):
        pass

    class Timeout(RequestException):
        pass

    requests_module.exceptions = types.SimpleNamespace(
        RequestException=RequestException,
        Timeout=Timeout,
    )
    requests_module.utils = types.SimpleNamespace(default_headers=lambda: {})
    requests_module.request = lambda *args, **kwargs: None
    requests_module.get = lambda *args, **kwargs: None
    requests_module.post = lambda *args, **kwargs: None

    spec = importlib.util.spec_from_file_location("blendermcp_addon_under_test", ROOT / "addon.py")
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(
        sys.modules,
        {"bpy": bpy, "bpy.props": props, "mathutils": mathutils, "requests": requests_module},
    ):
        spec.loader.exec_module(module)
    return module, bpy


class MeshyAddonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addon, cls.bpy = load_addon_module()

    def setUp(self):
        self.bpy.data.objects = FakeObjectStore()
        self.bpy.data.actions = []
        self.bpy.context.scene = types.SimpleNamespace(
            blendermcp_use_meshy=True,
            render=types.SimpleNamespace(fps=30, fps_base=1.0),
        )
        self.server = object.__new__(self.addon.BlenderMCPServer)
        self.server._get_meshy_api_key = lambda: "msy_test"

    def test_local_data_uri_and_single_image_contract(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as image_file:
            image_file.write(b"png-data")
            image_path = image_file.name
        self.addCleanup(lambda: os.path.exists(image_path) and os.unlink(image_path))

        response = FakeResponse(202, {"result": "single-task"})
        with mock.patch.object(self.addon.requests, "request", return_value=response) as request_call:
            result = self.server.create_meshy_image_task(input_image_path=image_path)

        self.assertEqual(result, {"task_id": "single-task", "task_type": "image-to-3d"})
        method, url = request_call.call_args.args
        kwargs = request_call.call_args.kwargs
        self.assertEqual(method, "POST")
        self.assertTrue(url.endswith("/openapi/v1/image-to-3d"))
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer msy_test")
        self.assertTrue(kwargs["json"]["image_url"].startswith("data:image/png;base64,"))
        self.assertEqual(kwargs["json"]["target_formats"], ["glb"])
        self.assertNotIn("should_remesh", kwargs["json"])

    def test_api_key_resolution_and_status(self):
        server = object.__new__(self.addon.BlenderMCPServer)
        preferences = types.SimpleNamespace(meshy_api_key="preference-key")
        self.bpy.context.preferences.addons = {
            self.addon.__name__: types.SimpleNamespace(preferences=preferences)
        }
        self.bpy.context.scene = types.SimpleNamespace(
            blendermcp_use_meshy=True,
            blendermcp_meshy_api_key="scene-key",
        )
        with mock.patch.dict(os.environ, {"BLENDERMCP_MESHY_API_KEY": "environment-key"}):
            self.assertEqual(server._get_meshy_api_key(), "preference-key")
            preferences.meshy_api_key = ""
            self.assertEqual(server._get_meshy_api_key(), "scene-key")
            self.bpy.context.scene.blendermcp_meshy_api_key = ""
            self.assertEqual(server._get_meshy_api_key(), "environment-key")
            self.assertTrue(server.get_meshy_status()["enabled"])

        self.bpy.context.scene.blendermcp_use_meshy = False
        self.assertFalse(server.get_meshy_status()["enabled"])

    def test_multi_image_url_order_and_contract(self):
        urls = ["https://example.com/front.png", "https://example.com/back.png"]
        response = FakeResponse(202, {"result": "multi-task"})
        with mock.patch.object(self.addon.requests, "request", return_value=response) as request_call:
            result = self.server.create_meshy_multi_image_task(
                input_image_urls=urls,
                should_remesh=True,
                target_polycount=12000,
            )

        self.assertEqual(result, {"task_id": "multi-task", "task_type": "multi-image-to-3d"})
        method, url = request_call.call_args.args
        payload = request_call.call_args.kwargs["json"]
        self.assertEqual(method, "POST")
        self.assertTrue(url.endswith("/openapi/v1/multi-image-to-3d"))
        self.assertEqual(payload["image_urls"], urls)
        self.assertEqual(payload["target_polycount"], 12000)

    def test_source_and_option_validation(self):
        with self.assertRaisesRegex(ValueError, "Only one"):
            self.addon._validate_meshy_image_sources(
                ["missing.png"], ["https://example.com/image.png"], 1, 4
            )
        with self.assertRaisesRegex(ValueError, "Between 1 and 4"):
            self.addon._validate_meshy_image_sources(None, [f"https://example.com/{i}.png" for i in range(5)], 1, 4)
        with self.assertRaisesRegex(ValueError, "require should_texture"):
            self.addon._build_meshy_generation_options(
                "image-to-3d", should_texture=False, enable_pbr=True
            )
        with self.assertRaisesRegex(ValueError, "between 100 and 300000"):
            self.addon._build_meshy_generation_options(
                "multi-image-to-3d", should_remesh=True, target_polycount=400000
            )
        smart_options = self.addon._build_meshy_generation_options(
            "image-to-3d",
            model_type="smart-topology",
            ai_model="meshy-t2",
            target_polycount=4000,
        )
        self.assertEqual(smart_options["model_type"], "smart-topology")
        self.assertNotIn("should_remesh", smart_options)

    def test_task_status_normalization_for_all_terminal_states(self):
        for status in ("PENDING", "IN_PROGRESS", "SUCCEEDED", "FAILED", "CANCELED"):
            with self.subTest(status=status):
                payload = {
                    "id": "task-1",
                    "type": "image-to-3d",
                    "status": status,
                    "progress": 50,
                    "preceding_tasks": 2,
                    "task_error": {"message": "failed"} if status == "FAILED" else {},
                    "model_urls": {"glb": "https://assets.example/model.glb?signature=secret"}
                    if status == "SUCCEEDED"
                    else {},
                }
                with mock.patch.object(self.server, "_meshy_request", return_value=payload):
                    result = self.server.get_meshy_task("task-1", "image-to-3d")
                self.assertEqual(result["status"], status)
                self.assertEqual(result["progress"], 50)
                if status == "FAILED":
                    self.assertEqual(result["task_error"]["message"], "failed")

        with mock.patch.object(self.server, "_meshy_request") as request_call:
            invalid = self.server.get_meshy_task("../other-task", "image-to-3d")
        self.assertIn("unsupported characters", invalid["error"])
        request_call.assert_not_called()

    def test_http_failures_and_malformed_response(self):
        expected_fragments = {
            401: "authentication failed",
            402: "insufficient credits",
            429: "limit reached",
            500: "temporarily unavailable",
        }
        for status_code, fragment in expected_fragments.items():
            with self.subTest(status_code=status_code):
                response = FakeResponse(status_code, {"message": "provider detail"})
                with mock.patch.object(self.addon.requests, "request", return_value=response):
                    result = self.server._meshy_request("GET", "/test")
                self.assertIn(fragment, result["error"].lower())
                self.assertEqual(result["http_status"], status_code)

        with mock.patch.object(
            self.addon.requests,
            "request",
            side_effect=self.addon.requests.exceptions.Timeout(),
        ):
            self.assertIn("timed out", self.server._meshy_request("GET", "/test")["error"])
        with mock.patch.object(
            self.addon.requests, "request", return_value=FakeResponse(200, malformed=True)
        ):
            self.assertIn("malformed JSON", self.server._meshy_request("GET", "/test")["error"])

    def _successful_task(self):
        return {
            "task_id": "task-1",
            "task_type": "image-to-3d",
            "status": "SUCCEEDED",
            "progress": 100,
            "task_error": {},
            "model_urls": {"glb": "https://assets.example/model.glb?signature=secret"},
        }

    def test_single_root_import_and_temporary_cleanup(self):
        root = FakeObject("Root", object_type="EMPTY")
        mesh = FakeObject("Part", parent=root, minimum=(-1, -2, -3), maximum=(4, 5, 6))
        imported_path = []

        def import_glb(filepath):
            imported_path.append(filepath)
            self.bpy.data.objects.extend([root, mesh])

        self.bpy.ops.import_scene.gltf = import_glb
        self.server.get_meshy_task = lambda *_args: self._successful_task()
        with mock.patch.object(self.addon.requests, "get", return_value=FakeResponse(200)):
            result = self.server.import_meshy_asset("task-1", "image-to-3d", "Chair")

        self.assertTrue(result["succeed"])
        self.assertEqual(result["logical_root"], "Chair")
        self.assertEqual(result["mesh_objects"], ["Part"])
        self.assertEqual(result["world_bounding_box"], [[-1, -2, -3], [4, 5, 6]])
        self.assertFalse(os.path.exists(imported_path[0]))

    def test_multi_root_import_preserves_roots_and_combines_bounds(self):
        first = FakeObject("First", minimum=(-2, 0, 0), maximum=(0, 1, 1))
        second = FakeObject("Second", minimum=(1, -1, -1), maximum=(3, 2, 2))

        def import_glb(filepath):
            del filepath
            self.bpy.data.objects.extend([first, second])

        self.bpy.ops.import_scene.gltf = import_glb
        self.server.get_meshy_task = lambda *_args: self._successful_task()
        with mock.patch.object(self.addon.requests, "get", return_value=FakeResponse(200)):
            result = self.server.import_meshy_asset("task-1", "image-to-3d", "Vehicle")

        self.assertTrue(result["succeed"])
        self.assertEqual(result["logical_root"], "Vehicle")
        self.assertEqual(first.parent.name, "Vehicle")
        self.assertEqual(second.parent.name, "Vehicle")
        self.assertEqual(result["world_bounding_box"], [[-2, -1, -1], [3, 2, 2]])

    def test_import_preconditions_and_cleanup_on_failure(self):
        self.server.get_meshy_task = lambda *_args: {
            "status": "IN_PROGRESS",
            "task_error": {},
            "model_urls": {},
        }
        with mock.patch.object(self.addon.requests, "get") as download:
            result = self.server.import_meshy_asset("task-1", "image-to-3d", "Asset")
        self.assertFalse(result["succeed"])
        download.assert_not_called()

        self.server.get_meshy_task = lambda *_args: {
            **self._successful_task(),
            "model_urls": {},
        }
        result = self.server.import_meshy_asset("task-1", "image-to-3d", "Asset")
        self.assertIn("no GLB", result["error"])

        failure_path = []

        def fail_import(filepath):
            failure_path.append(filepath)
            raise RuntimeError("import failed")

        self.server.get_meshy_task = lambda *_args: self._successful_task()
        self.bpy.ops.import_scene.gltf = fail_import
        with mock.patch.object(self.addon.requests, "get", return_value=FakeResponse(200)):
            result = self.server.import_meshy_asset("task-1", "image-to-3d", "Asset")
        self.assertFalse(result["succeed"])
        self.assertFalse(os.path.exists(failure_path[0]))

    def test_resource_registry_and_model_source_data_uri(self):
        self.assertEqual(
            set(self.addon.MESHY_RESOURCES),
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
        self.assertEqual(
            self.addon.MESHY_RESOURCES["rig"]["collection_path"],
            "/openapi/v1/rigging",
        )
        self.assertEqual(
            self.addon.MESHY_RESOURCES["animate"]["result_family"],
            "animation",
        )

        with tempfile.NamedTemporaryFile(suffix=".glb", delete=False) as model_file:
            model_file.write(b"private-model-bytes")
            model_path = model_file.name
        self.addCleanup(lambda: os.path.exists(model_path) and os.unlink(model_path))
        kind, payload = self.addon._meshy_model_source_payload(
            input_model_path=model_path
        )
        self.assertEqual(kind, "local")
        self.assertTrue(
            payload["model_url"].startswith(
                "data:application/octet-stream;base64,"
            )
        )
        with self.assertRaisesRegex(ValueError, "Exactly one"):
            self.addon._validate_meshy_model_source(
                input_task_id="task-1", input_model_url="https://example.com/a.glb"
            )
        with self.assertRaisesRegex(ValueError, "absolute"):
            self.addon._validate_meshy_model_source(input_model_path="relative.glb")
        with self.assertRaisesRegex(ValueError, "\.glb"):
            self.addon._validate_meshy_model_source(
                input_model_url="https://example.com/a.fbx"
            )

    def test_remesh_and_resize_http_contracts(self):
        response = FakeResponse(202, {"result": "new-task"})
        with mock.patch.object(
            self.addon.requests, "request", return_value=response
        ) as request_call:
            remesh = self.server.create_meshy_remesh_task(
                input_task_id="source-task",
                topology="quad",
                target_polycount=12000,
            )
        self.assertEqual(remesh, {"task_id": "new-task", "task_type": "remesh"})
        remesh_payload = request_call.call_args.kwargs["json"]
        self.assertEqual(remesh_payload["target_formats"], ["glb"])
        self.assertEqual(remesh_payload["topology"], "quad")
        self.assertNotIn("resize_height", remesh_payload)
        self.assertNotIn("convert_format_only", remesh_payload)

        with mock.patch.object(self.server, "_meshy_request") as request_call:
            invalid = self.server.create_meshy_remesh_task(
                input_task_id="source-task",
                target_polycount=1000,
                decimation_mode=2,
            )
        self.assertIn("mutually exclusive", invalid["error"])
        request_call.assert_not_called()

        with mock.patch.object(
            self.addon.requests, "request", return_value=response
        ) as request_call:
            resize = self.server.create_meshy_resize_task(
                input_model_url="https://example.com/model.glb?token=private",
                resize_longest_side=2.5,
                origin_at="center",
            )
        self.assertEqual(resize["task_type"], "resize")
        resize_payload = request_call.call_args.kwargs["json"]
        self.assertEqual(resize_payload["resize_longest_side"], 2.5)
        self.assertEqual(resize_payload["origin_at"], "center")

        with mock.patch.object(self.server, "_meshy_request") as request_call:
            invalid = self.server.create_meshy_resize_task(
                input_task_id="source-task", auto_size=False
            )
        self.assertIn("Exactly one", invalid["error"])
        request_call.assert_not_called()

    def test_uv_retexture_contracts_and_refreshed_chain(self):
        with mock.patch.object(
            self.server, "_meshy_request", return_value={"result": "uv-task"}
        ) as request_call:
            result = self.server.create_meshy_uv_unwrap_task(
                input_task_id="source-task"
            )
        self.assertEqual(result, {"task_id": "uv-task", "task_type": "uv-unwrap"})
        self.assertEqual(request_call.call_args.args[1], "/openapi/v1/uv-unwrap")
        self.assertEqual(request_call.call_args.args[2], {"input_task_id": "source-task"})

        self.server.get_meshy_task = lambda *_args: {
            "status": "SUCCEEDED",
            "model_urls": {
                "glb": "https://assets.example/fresh.glb?signature=secret"
            },
        }
        with mock.patch.object(
            self.server, "_meshy_request", return_value={"result": "texture-task"}
        ) as request_call:
            result = self.server.create_meshy_retexture_task(
                uv_task_id="uv-task",
                text_style_prompt="painted ceramic",
                enable_pbr=True,
            )
        self.assertEqual(result["task_type"], "retexture")
        payload = request_call.call_args.args[2]
        self.assertEqual(
            payload["model_url"],
            "https://assets.example/fresh.glb?signature=secret",
        )
        self.assertTrue(payload["enable_original_uv"])
        self.assertEqual(payload["target_formats"], ["glb"])

        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as image_file:
            image_file.write(b"private-style")
            image_path = image_file.name
        self.addCleanup(lambda: os.path.exists(image_path) and os.unlink(image_path))
        with mock.patch.object(
            self.server, "_meshy_request", return_value={"result": "texture-task"}
        ) as request_call:
            self.server.create_meshy_retexture_task(
                input_task_id="source-task", style_image_path=image_path
            )
        self.assertTrue(
            request_call.call_args.args[2]["image_style_url"].startswith(
                "data:image/png;base64,"
            )
        )

    def test_rigging_animation_and_specialized_normalization(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as image_file:
            image_file.write(b"texture")
            image_path = image_file.name
        self.addCleanup(lambda: os.path.exists(image_path) and os.unlink(image_path))
        with mock.patch.object(
            self.server, "_meshy_request", return_value={"result": "rig-task"}
        ) as request_call:
            result = self.server.create_meshy_rigging_task(
                input_task_id="source-task",
                height_meters=1.8,
                texture_image_path=image_path,
            )
        self.assertEqual(result, {"task_id": "rig-task", "task_type": "rig"})
        rig_payload = request_call.call_args.args[2]
        self.assertEqual(rig_payload["height_meters"], 1.8)
        self.assertTrue(rig_payload["texture_image_url"].startswith("data:image/png;base64,"))

        with mock.patch.object(
            self.server, "_meshy_request", return_value={"result": "animation-task"}
        ) as request_call:
            result = self.server.create_meshy_animation_task("rig-task", 9999)
        self.assertEqual(
            result, {"task_id": "animation-task", "task_type": "animate"}
        )
        self.assertEqual(request_call.call_args.args[2]["action_id"], 9999)

        payload = {
            "id": "rig-task",
            "type": "rig",
            "status": "SUCCEEDED",
            "consumed_credits": 5,
            "result": {
                "rigged_character_glb_url": "https://assets.example/rig.glb",
                "basic_animations": {
                    "walking_glb_url": "https://assets.example/walk.glb"
                },
            },
        }
        normalized = self.addon._normalize_meshy_task(payload, "fallback", "rig")
        self.assertEqual(normalized["consumed_credits"], 5)
        self.assertEqual(normalized["available_output_variants"], ["default", "walking"])
        self.assertNotIn("model_urls", normalized)

    def test_endpoint_specific_error_mapping(self):
        uv_bad = self.server._meshy_http_error(
            400, "source has 50001 faces", operation="uv-unwrap"
        )
        self.assertIn("40,000", uv_bad["error"])
        uv_gated = self.server._meshy_http_error(
            404, "not found", operation="uv-unwrap"
        )
        self.assertIn("account", uv_gated["error"])
        rig_bad = self.server._meshy_http_error(
            422, "pose failed at https://private.example/model.glb", operation="rig"
        )
        self.assertIn("standard biped", rig_bad["error"])
        self.assertNotIn("private.example", rig_bad["error"])

    def test_rig_and_animation_import_verification_and_timing(self):
        armature = FakeObject("Armature", object_type="ARMATURE")
        mesh = FakeObject("Body", parent=armature)

        def import_animated_glb(filepath):
            self.assertTrue(os.path.exists(filepath))
            self.bpy.data.objects.extend([armature, mesh])
            action = FakeAction("Walk", (1.0, 48.0))
            armature.animation_data = types.SimpleNamespace(
                action=action, nla_tracks=[]
            )
            self.bpy.data.actions.append(action)

        self.bpy.ops.import_scene.gltf = import_animated_glb
        self.server.get_meshy_task = lambda *_args: {
            "status": "SUCCEEDED",
            "result": {
                "animation_glb_url": "https://assets.example/animate.glb?secret=yes"
            },
        }
        with mock.patch.object(
            self.addon.requests, "get", return_value=FakeResponse(200)
        ):
            result = self.server.import_meshy_asset(
                "animate-task", "animate", "HeroAnimation"
            )
        self.assertTrue(result["succeed"])
        self.assertEqual(result["armature_objects"], ["HeroAnimation"])
        self.assertEqual(result["skinned_mesh_objects"], ["Body"])
        self.assertEqual(result["actions"][0]["frame_range"], [1.0, 48.0])
        self.assertEqual(result["actions"][0]["affected_armatures"], ["HeroAnimation"])
        self.assertEqual(result["scene_fps"], 30.0)
        self.assertEqual(self.bpy.context.scene.render.fps, 30)

        armature_only = FakeObject("ArmatureOnly", object_type="ARMATURE")

        def import_armature_glb(filepath):
            del filepath
            self.bpy.data.objects.append(armature_only)
            self.bpy.data.actions.append(FakeAction("Run"))

        self.bpy.data.objects = FakeObjectStore()
        self.bpy.data.actions = []
        self.bpy.ops.import_scene.gltf = import_armature_glb
        self.server.get_meshy_task = lambda *_args: {
            "status": "SUCCEEDED",
            "result": {
                "basic_animations": {
                    "running_armature_glb_url": "https://assets.example/run-armature.glb"
                }
            },
        }
        with mock.patch.object(
            self.addon.requests, "get", return_value=FakeResponse(200)
        ):
            result = self.server.import_meshy_asset(
                "rig-task", "rig", "RunArmature", "running-armature"
            )
        self.assertTrue(result["succeed"])
        self.assertEqual(result["mesh_objects"], [])
        self.assertEqual(result["output_variant"], "running-armature")

    def test_character_import_reports_missing_skin_and_actions(self):
        armature = FakeObject("Armature", object_type="ARMATURE")
        unbound_mesh = FakeObject("Body")

        def import_without_skin_or_action(filepath):
            del filepath
            self.bpy.data.objects.extend([armature, unbound_mesh])

        self.bpy.ops.import_scene.gltf = import_without_skin_or_action
        with mock.patch.object(
            self.addon.requests, "get", return_value=FakeResponse(200)
        ):
            self.server.get_meshy_task = lambda *_args: {
                "status": "SUCCEEDED",
                "result": {"rigged_character_glb_url": "https://example.com/rig.glb"},
            }
            rig_result = self.server.import_meshy_asset("rig-task", "rig", "BrokenRig")
        self.assertFalse(rig_result["succeed"])
        self.assertIn("skinned mesh", rig_result["error"])

        self.bpy.data.objects = FakeObjectStore()
        self.bpy.data.actions = []
        armature = FakeObject("Armature", object_type="ARMATURE")
        bound_mesh = FakeObject("Body", parent=armature)

        def import_without_action(filepath):
            del filepath
            self.bpy.data.objects.extend([armature, bound_mesh])

        self.bpy.ops.import_scene.gltf = import_without_action
        self.server.get_meshy_task = lambda *_args: {
            "status": "SUCCEEDED",
            "result": {"animation_glb_url": "https://example.com/animate.glb"},
        }
        with mock.patch.object(
            self.addon.requests, "get", return_value=FakeResponse(200)
        ):
            animation_result = self.server.import_meshy_asset(
                "animate-task", "animate", "BrokenAnimation"
            )
        self.assertFalse(animation_result["succeed"])
        self.assertIn("Blender Action", animation_result["error"])


if __name__ == "__main__":
    unittest.main()
