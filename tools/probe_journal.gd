## Run through verify_journal.py on a fresh isolated stage.
extends SceneTree

const DT := 1. / 60.
var stage
var failures := 0


func _initialize() -> void:
    run.call_deferred()


func check(passed: bool, label: String) -> void:
    if not passed:
        failures += 1
        push_error(label)


func volume() -> float:
    var field = stage._surface._field
    var total := 0.
    for i: int in field.wet.size():
        total += field.wet[i] + field.ink[4*i]
    return total


func disturb() -> void:
    for i in 300:
        if i % 53 == 0:
            check(stage.footstep(Vector2(62+i%81,82),.92), "Wet step")
        if i % 123 == 0:
            check(stage.sweep_surface(Vector3(38,88,0),Vector3(129,89,0),.6), "Surface sweep")
        stage.advance(DT)


func rejected(bad: Dictionary) -> void:
    var prior := var_to_bytes(stage.save_state())
    check(not stage.load_state(bad), "Invalid save accepted")
    check(prior == var_to_bytes(stage.save_state()), "Invalid save changed live data")


func water() -> void:
    var initial := volume()
    check(stage.footstep(Vector2(63,79)), "Initial disturbance")
    stage.advance(.041)
    var saved: Dictionary = stage.save_state()
    var bytes := var_to_bytes(saved)
    check(not saved.water.active.is_empty(), "Missing active tiles")
    check(not saved.water.touched.is_empty(), "Missing visited tiles")
    check(saved.remainder > 0., "Missing sub-tick time")
    disturb()
    var expected: Dictionary = stage.save_state()
    check(bytes == var_to_bytes(saved), "Snapshot aliases live water")
    var copy: Dictionary = bytes_to_var(bytes)
    check(stage.load_state(copy), "Fresh snapshot rejected")
    check(var_to_bytes(stage.save_state()) == bytes, "Snapshot did not round-trip")
    copy.water.ink[0] = 51.
    copy.water.east[0] = 13.
    copy.water.south[0] = 32.
    copy.water.active.clear()
    check(var_to_bytes(stage.save_state()) == bytes, "Live water aliases the loaded snapshot")
    disturb()
    var actual: Dictionary = stage.save_state()
    for channel in ["ink","east","south"]:
        check(expected.water[channel].to_byte_array() == actual.water[channel].to_byte_array(), channel)
    check(var_to_bytes(expected) == var_to_bytes(actual), "Live state differs after 300 ticks")
    check(absf(volume() - initial) <= .00001, "Water volume changed")
    var flipped := saved.duplicate(true)
    flipped.water.active.reverse()
    flipped.water.touched.reverse()
    check(stage.load_state(flipped), "Reordered tiles rejected")
    check(stage.save_state().water.active == flipped.water.active, "Tile order was not restored")
    disturb()
    var reordered: Dictionary = stage.save_state()
    for channel in ["ink","east","south"]:
        check(expected.water[channel] == reordered.water[channel], "Tile order affected " + channel)
    for key in ["schema","fingerprint","ms","remainder","water"]:
        var bad := saved.duplicate(true)
        bad.erase(key)
        rejected(bad)
    var bad := saved.duplicate(true)
    bad.schema += 1
    rejected(bad)
    bad = saved.duplicate(true)
    bad.fingerprint = "different"
    rejected(bad)
    bad = saved.duplicate(true)
    bad.water.ink.resize(8)
    rejected(bad)
    bad = saved.duplicate(true)
    bad.water.east[1] = NAN
    rejected(bad)
    bad = saved.duplicate(true)
    bad.water.touched.append(Vector2i(-1,0))
    rejected(bad)
    print("Water: 300 ticks, save ", bytes.size(), " bytes, volume difference ", absf(volume()-initial))


func empty() -> void:
    stage.set_hour(2.)
    stage.advance(.405)
    var data: Dictionary = stage.save_state()
    stage.set_hour(5.)
    stage.advance(1.)
    check(stage.load_state(data), "Save without interaction")
    check(stage.climate(405).hour == 2., "Lost hour in a dry stage")
    check(data.water.is_empty(), "Spurious water on empty stage")
    check(data.fingerprint.length() == 64, "Fingerprint is not a SHA-256 digest")
    stage.recipe.size[0] += 1
    rejected(data)
    stage.recipe.size[0] -= 1
    stage.journal = true
    stage.advance(6.75)
    check(stage._journal.checkpoints.size() == 4, "Long advance lost checkpoints")
    for i in range(4):
        check(stage._journal.checkpoints[i].tick == i*120,"Checkpoint spacing changed")
    check(stage.seek_live(4200) and absf(stage._ms-4200.) < .00001,"Partial long advance")
    stage.wet_pixels_seek(0)
    check(not stage.seek_live(4200),"Authored clock jump retained old history")


func edit() -> void:
    stage.set_weather({"wind":.37,"rain":.59,"cover":.18},.6)
    stage.set_environment_light(.8,Vector3(1.,.55,.47))
    check(stage.set_light("flame", Color.ORANGE, 2.5, 28.,.15), "Lamp settings")
    check(stage.move_light("free",Vector2(45,76),38), "Free lamp")
    check(stage.play_actor("courier","walk"), "Walking action")
    check(stage.place_actor("courier", Vector2i(68,78)), "Changed pivot")
    check(stage.flip_actor("courier",true), "Changed facing")
    check(stage.set_relative_wind("scarf",.42), "Relative wind")
    check(stage.set_fabric_wetness("tail",.4), "Wet cloth")
    check(stage.set_surface_light("maple",.8), "Detach member")
    check(stage.add_gust(130,20.,60.,.8) == 1, "First live gust")
    stage.pose_actor("sibling",730)
    check(stage.footstep(Vector2(102,76)), "Impact")


func world() -> void:
    var start: Dictionary = stage.save_state()
    check(stage._separate.is_empty(), "Nonempty initial spare list")
    stage.advance(.075)
    edit()
    stage.advance(.371)
    var saved: Dictionary = stage.save_state()
    check(not saved.plants.is_empty() and not saved.loose.is_empty(),"Missing live bodies")
    check(not saved.cloth.is_empty() and not saved.gusts.is_empty(),"Missing cloth or gust")
    check(stage._separate == ["maple"], "Rank spare not used")
    var bytes := var_to_bytes(saved)
    var pose: Dictionary = stage.actor_pose("courier")
    var wet: Vector2 = stage.fabric_wetness("courier")
    disturb()
    var end := var_to_bytes(stage.save_state())
    check(stage.load_state(start), "Load pristine room")
    check(stage._separate.is_empty(), "Spare survived restoring the original rank")
    check(var_to_bytes(stage.save_state()) == var_to_bytes(start), "Lost initial live state")
    check(bytes == var_to_bytes(saved), "Snapshot changed with playback")
    var copy: Dictionary = bytes_to_var(bytes)
    check(stage.load_state(copy), "Load mid-step")
    check(stage._separate == ["maple"], "Lost spare assignment")
    check(stage.actor_pose("courier") == pose, "Pose was not restored")
    check(stage.fabric_wetness("courier") == wet, "Damp cloth changed on load")
    for key in ["overrides","plants","loose","cloth","gusts"]: copy[key].clear()
    check(bytes == var_to_bytes(stage.save_state()), "State aliases input or changed during round-trip")
    disturb()
    check(end == var_to_bytes(stage.save_state()), "Live world differs after 300 ticks")
    check(stage.add_gust(6600,30.,60.,.3) == 2, "Lost gust counter")
    stage._surface._bed[0] ^= 1
    rejected(saved)
    stage._surface._bed[0] ^= 1
    for key in ["loose","cloth","overrides","plants","gusts"]:
        var bad := saved.duplicate(true)
        bad[key] = null
        rejected(bad)
    var malformed := saved.duplicate(true)
    malformed.loose.leaf.at = Vector3(-1,-1,50)
    rejected(malformed)
    malformed = saved.duplicate(true)
    malformed.overrides.actions.courier.clip = "missing"
    rejected(malformed)
    malformed = saved.duplicate(true)
    malformed.gusts[0].shape = 770
    rejected(malformed)
    print("Room: 300 ticks, full snapshot ", bytes.size(), " bytes")


func replay() -> void:
    if not stage.has_method("seek_live"):
        check(false,"Missing seek_live")
        return
    check(not stage.journal and not stage.seek_live(0), "History should be off by default")
    var clean: Dictionary = stage.save_state()
    stage.journal = true
    var expected := {}
    var amounts := {}
    var random := RandomNumberGenerator.new()
    random.seed = 69291
    for i in range(1,301):
        stage.advance(DT)
        match i:
            11: edit()
            48:
                var patch := {"rain":.2,"cover":.3}
                stage.set_weather(patch,.42)
                patch.rain = 1.
            73: stage.place_actor("courier", Vector2i(44,76))
            95: stage.release_light("free")
            101: stage.set_hour(2.)
            122: stage.restore_light("flame")
            134: stage.restore_surface_light("maple")
            143: stage.set_fabric_wetness("tail",-1.)
            147: stage.restore_environment_light()
            152: stage._toggle_dry()
            156: stage.play_actor("courier","idle",true)
            168: stage.set_weather({})
            177: stage.follow_sun()
            187: stage._toggle_dry()
            190: stage.reset_interactions()
            211: stage.pose_actor("sibling",-1)
            225: stage.place_actor("sibling",Vector2i(92,71))
            239: stage.add_gust(4400,155.,-82.,-.9)
            243: stage.flip_actor("sibling",true)
            256: stage.move_light("free",Vector2(70,80),27.)
            263: stage._release_lights()
            267: stage.set_relative_wind("scarf",.71)
            288: stage.set_hour(15.)
        if i % 23 == 0:
            var at := Vector2(random.randi_range(16,144),random.randi_range(83,95))
            stage.footstep(at,.74)
        if i % 67 == 0: stage.sweep_surface(Vector3(61,74,0),Vector3(120,72,0))
        if i in [3,20,59,117,120,121,147,180,210,239,240,269,300]:
            expected[i] = var_to_bytes(stage.save_state())
            amounts[i] = volume()
    check(stage._journal.checkpoints.size() == 3, "Missing 120 tick snapshots")
    var count: int = stage._journal.events.size()
    for i in [300,180,121,120,147,239,240,20,117,3,59,210,269,300]:
        check(stage.seek_live(i*1000./60.), "Cannot seek to %d" % i)
        check(var_to_bytes(stage.save_state()) == expected[i], "Diverged at tick %d" % i)
        check(absf(volume()-amounts[i]) <= .00001, "Volume changed at tick %d" % i)
        check(stage._journal.events.size() == count, "Replay recorded itself")
    check(not stage.seek_live(5001) and not stage.seek_live(-1),"Outside history accepted")
    check(var_to_bytes(stage.save_state()) == expected[300],"Failed seek changed world")
    check(stage.seek_live(1500.5),"Sub-tick seek")
    check(absf(stage._ms-1500.5)<.00001,"Wrong sub-tick time")
    stage.set_weather({"rain":.88})
    stage.advance(.138)
    var branch := var_to_bytes(stage.save_state())
    check(not stage.seek_live(4000),"Old future survived branching")
    check(stage.seek_live(1000) and stage.seek_live(1638.5),"Lost past when branching")
    check(var_to_bytes(stage.save_state()) == branch, "Branch diverged")
    check(stage.load_state(clean), "Cannot restart after seeking")
    check(not stage.seek_live(20),"Previous recording survived load")
    expected = {}
    for i in 337:
        if i == 7: edit()
        if i == 113:
            stage.defer_updates = true
            stage.set_hour(15.)
        if i == 170: stage.defer_updates = false
        if i == 249: stage.view = "paint"
        if i % 41 == 0: stage.place_actor("courier",Vector2i(33+i%73,78))
        stage.advance([.008,.011,.033,.026,.004][i%5])
        if i in [12,26,93,119,155,192,237,253,295,336]:
            expected[stage._ms] = var_to_bytes(stage.save_state())
    var times: Array = expected.keys()
    times.reverse()
    for t in times:
        check(stage.seek_live(t), "Cannot seek to irregular frame")
        check(var_to_bytes(stage.save_state()) == expected[t], "Irregular frame mismatch at %f" % t)
    stage.journal = false
    check(stage._journal == null, "Disabled journal retained snapshots")
    print("Journal: 300 fixed ticks, 337 irregular advances, 24 replays, sub-tick branch")


func run() -> void:
    stage = load("res://stage.tscn").instantiate()
    root.add_child(stage)
    stage.set_process(false)
    if not stage.has_method("save_state") or not stage.has_method("load_state"):
        push_error("Missing live save API")
        quit(1)
        return
    var mode := OS.get_cmdline_user_args()[0]
    match mode:
        "water": water()
        "empty": empty()
        "world":
            world()
            stage.free()
            stage = load("res://stage.tscn").instantiate()
            root.add_child(stage)
            stage.set_process(false)
            replay()
        _: check(false,"Invalid trial")
    if not failures: print("Passed ",mode)
    quit(1 if failures else 0)
