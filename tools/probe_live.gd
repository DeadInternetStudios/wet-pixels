## Probe the actual live scene, same-layout reloads and the topology-changing path.
extends SceneTree

var failed := false


func _initialize() -> void:
    run.call_deferred()


func check(ok: bool, message: String) -> void:
    if not ok:
        failed = true
        push_error(message)


func run() -> void:
    var scene: PackedScene = load("res://addons/wet_pixels/live.tscn")
    if not scene:
        quit(1)
        return
    var live = scene.instantiate()
    root.add_child(live)
    live.set_process(false)
    var stage = live.stage
    if not stage or not stage.has_method("reload"):
        push_error("Missing live stage")
        quit(1)
        return
    stage.set_process(false)
    check(not stage.playing and stage._ms == 5600 and stage.view == "paint", "Start paused in paint")
    var click := InputEventMouseButton.new()
    click.pressed = true
    click.button_index = MOUSE_BUTTON_LEFT
    click.position = Vector2(114,28)
    live._input(click)
    var hit := live._read("res://pick.json") as Dictionary
    check(hit.get("actor") == "maple" and hit.get("pose") == 14, "Live pick at the paused frame")
    stage.set_weather({"wind":1., "wet":1., "cover":0.})
    stage.set_hour(2.)
    stage.play_actor("courier","walk")
    stage.flip_actor("courier",true)
    stage.place_actor("courier",Vector2i(74,76))
    stage.set_fabric_wetness("tail",.6)
    stage.set_light("flame", Color.RED,4.,32.)
    stage.set_surface_light("maple",.25)
    stage.set_environment_light(.3,Vector3(.4,.5,.65))
    var at := Vector2(63,79)
    check(stage.footstep(at), "Live water tap")
    var wet: Dictionary = stage.surface_at(at)
    var actor: Dictionary = stage.actor_pose("courier")
    var count: int = stage.get_child_count()
    var face_ids := []
    for face in stage._faces: face_ids.append(face.get_instance_id())
    var bed = stage._surface
    var settings: Dictionary = stage.recipe.duplicate(true)
    for i: int in 100:
        check(stage.reload(settings), "Reload failed")
        check(stage.get_child_count()==count,"Growth in stage children")
        for j: int in stage._faces.size():
            check(stage._faces[j].get_instance_id()==face_ids[j],"Recreated a mesh")
    check(stage._surface == bed and stage.surface_at(at) == wet, "Water changed")
    check(stage.actor_pose("courier") == actor, "Lost actor overrides")
    check(stage._lamp_settings.flame.power == 4. and stage._surface_light.maple.r == .25, "Light edits")
    check(is_equal_approx(stage._environment.a,.3) and is_equal_approx(stage._response.tail.forced,.6),
        "Lost environment or fabric edit")
    check(stage._ms == 5600 and stage.climate(5600).hour == 2., "Lost live clock")
    check(not stage.playing and stage.view == "paint", "Lost mode")
    var extra: Dictionary = settings.duplicate(true)
    var new_actor: Dictionary = settings.surfaces.back().duplicate(true)
    new_actor.name = "temporary"
    new_actor.erase("drift")
    extra.surfaces.append(new_actor)
    check(stage.reload(extra) and stage.get_child_count()==count+1,"Add a face")
    check(stage.reload(settings) and stage.get_child_count()==count,"Remove a face")
    check(stage._surface == bed, "Unchanged bed lost live water")
    var changed: Dictionary = settings.duplicate(true)
    var bytes := Marshalls.base64_to_raw(changed.interaction.bed)
    bytes[1] ^= 1
    changed.interaction.bed = Marshalls.raw_to_base64(bytes)
    check(stage.reload(changed) and stage._surface != bed,"Mismatch failed to clear water")
    check(not stage.reload({}), "Invalid stage should be refused")
    check(stage.get_child_count()==count and stage.recipe == changed, "Invalid stage replaced good frame")
    print("LIVE CHECK 100 reloads, preserved ",count," children, controls and bed. Topology passed.")
    live.free()
    quit(1 if failed else 0)
