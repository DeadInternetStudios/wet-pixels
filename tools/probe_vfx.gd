## Exercise the same public host methods a game uses. See verify_vfx.py.
extends SceneTree

var failures := 0


func _initialize() -> void:
    run.call_deferred()


func check(passed: bool, label: String) -> void:
    if passed: return
    failures += 1
    push_error(label)


func run() -> void:
    var stage = load("res://stage.tscn").instantiate()
    root.add_child(stage)
    stage.set_process(false)
    for cue: Dictionary in stage.recipe.vfx:
        var ms := int(cue.start_ms)
        stage.wet_pixels_seek(ms-1)
        check(stage.vfx_pose(cue.name).is_empty(), cue.name+" started early")
        stage.wet_pixels_seek(ms)
        check(stage.vfx_pose(cue.name).frame == 0, cue.name+" missed the first cel")
        stage.wet_pixels_seek(ms+int(cue.duration_ms)-1)
        check(stage.vfx_pose(cue.name).frame == cue.count-1, cue.name+" missed the last cel")
        stage.wet_pixels_seek(ms+int(cue.duration_ms))
        check(stage.vfx_pose(cue.name).is_empty(), cue.name+" held past its end")

    stage.wet_pixels_seek(0)
    check(not stage.play_vfx("missing"), "Unknown cue accepted")
    check(not stage.play_vfx("fire",Vector2.ZERO), "Screen position accepted")
    check(not stage.play_vfx("fire",Vector3.INF), "Infinite position accepted")
    check(stage.play_actor("courier","walk"), "Could not walk")
    check(stage.play_vfx("energy"), "Could not restart")
    stage.advance(.12)
    var pose: Dictionary = stage.vfx_pose("energy")
    check(pose.at == stage.actor_pose("courier").sockets.hand+Vector3(0,2,2), "Lost hand")
    check(not pose.flipped, "Incorrect default facing")
    check(stage.flip_actor("courier", true), "Cannot flip")
    check(stage.place_actor("courier",Vector2i(105,79)), "Cannot move")
    pose = stage.vfx_pose("energy")
    check(pose.at == stage.actor_pose("courier").sockets.hand+Vector3(0,2,2), "Lost flipped hand")
    check(pose.flipped, "Effect did not flip")
    var held: Dictionary = pose.duplicate()
    pose.frame = -1
    check(stage.vfx_pose("energy") == held, "Mutable public pose")

    stage.journal = true
    var pin := Vector3(80,73,4)
    check(stage.play_vfx("energy",pin), "Pin rejected")
    stage.advance(.2)
    var saved: Dictionary = stage.save_state()
    var current: Dictionary = stage.vfx_pose("energy")
    check(current.at == pin and not current.flipped, "Pin inherited the actor's transform")
    stage.advance(.1)
    check(stage.stop_vfx("energy") and stage.vfx_pose("energy").is_empty(), "Stop failed")
    stage.advance(.2)
    check(stage.seek_live(320.), "Could not rewind")
    check(stage.vfx_pose("energy") == current, "Replayed pin or clock differs")
    check(stage.seek_live(600.) and stage.vfx_pose("energy").is_empty(), "Replayed stop differs")
    var broken := saved.duplicate(true)
    broken.overrides.vfx.energy.at = Vector3.INF
    check(not stage.load_state(broken) and stage.vfx_pose("energy").is_empty(), "Corrupt save applied")
    check(stage.load_state(saved), "Restore failed")
    saved.overrides.vfx.energy.at = Vector3.ZERO
    stage.wet_pixels_seek(320)
    check(stage.vfx_pose("energy") == current, "Save aliased a live transform")
    check(stage.restore_vfx("energy") and stage.vfx_pose("energy").is_empty(), "Authored delay lost")
    stage.wet_pixels_seek(21320)
    check(stage.vfx_pose("energy").flipped, "Restored cue lost mount")

    # The viewer's reset must restore both a muted cue and a pinned replay.
    stage.wet_pixels_seek(0)
    check(stage.stop_vfx("fog") and stage.play_vfx("energy",pin), "Reset setup failed")
    check(stage.vfx_pose("fog").is_empty() and stage.vfx_pose("energy").at == pin, "Edits missing")
    var reset := InputEventKey.new()
    reset.keycode = KEY_0
    reset.pressed = true
    stage._unhandled_input(reset)
    check(not stage.vfx_pose("fog").is_empty(), "Reset left fog stopped")
    check(stage.vfx_pose("energy").is_empty(), "Reset kept a pinned replay")
    check(stage.save_state().overrides.vfx.is_empty(), "Reset kept VFX edits in the journal")
    if failures == 0: print("Passed ",stage.recipe.vfx.size()," VFX cues")
    quit(int(failures > 0))
