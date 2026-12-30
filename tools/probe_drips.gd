## A timer fixture at the real socket. Playback must agree with the independent Python lookup.
extends SceneTree

var stage
var landed := []
var playback := {}
var failures := 0
var fixture: String
var most_rings := 0


func _initialize() -> void:
    run.call_deferred()


func check(ok: bool, label: String) -> void:
    if not ok:
        if failures < 5: push_error(label)
        failures += 1


func sample(row: Array, replay: bool) -> void:
    var ms := int(row[0])
    var resolved := []
    for item: Array in row[1]:
        var id: String = item[0]
        var pose: Dictionary = stage.actor_pose(id)
        check(pose.frame == item[1],"Different pose at %d" % ms)
        var logical: int = stage._actor_ids[id]
        var slot = stage._composer._slots[logical]
        var expected := []
        for xy: Array in item[2]: expected.append(Vector2i(xy[0],xy[1]))
        check(slot.drops == expected,"Different drops at %d" % ms)
        for xy: Vector2i in expected:
            var owner: Dictionary = stage._composer.owner_at(logical,xy)
            check(owner.get("part","") == "@drop","Stamp missing at %d" % ms)
        var image: Image = stage._composer.images[slot.layer]
        for x in range(slot.origin.x,slot.bounds.end.x):
            check(image.get_pixel(x,slot.bounds.end.y).a8 == 0,"Stamp crossed page border at %d" % ms)
        resolved.append([pose,slot.drops.duplicate()])
    var rings: Array = stage._field.rings
    most_rings = maxi(most_rings,rings.size())
    check(rings.size() == row[2].size(),"Different ring count at %d" % ms)
    for i in mini(rings.size(),row[2].size()):
        for c in 4:
            check(absf(rings[i][c]-row[2][i][c]) < .00001,"Wrong ring at %d" % ms)
    resolved.append(rings.duplicate(true))
    if ms == 6339 and fixture == "timer":
        var hit: Dictionary = stage.explain(Vector2(111,41))
        check(hit.get("part","") == "@drop","Live picker missed the falling stamp")
    if replay: check(playback[ms] == resolved,"Seek changed the frame at %d" % ms)
    else: playback[ms] = resolved


func run() -> void:
    stage = load("res://stage.tscn").instantiate()
    root.add_child(stage)
    stage.set_process(false)
    if not stage.has_signal("drop_landed"):
        push_error("Missing drop_landed")
        quit(1)
        return
    stage.drop_landed.connect(func(id,at,amount): landed.append([id,at,amount]))
    var table: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(OS.get_cmdline_user_args()[0]))
    fixture = table.fixture
    var dry := var_to_bytes(stage.save_state().water)
    var prior := 0
    for row: Array in table.play:
        var t := int(row[0])
        stage.advance((t-prior)/1000.)
        sample(row,false)
        prior = t
    if fixture == "timer":
        check(landed.size() == 16,"Two cycles of irregular playback")
    if fixture == "timer" and landed.size() == 16:
        check(landed[4] == ["maple",Vector2(111,65),1.5],"Wrong landing address or volume")
    landed.clear()
    for i: int in table.seeks:
        var row: Array = table.play[i]
        stage.wet_pixels_seek(int(row[0]))
        sample(row,true)
    check(landed.is_empty(),"An authored seek sent events")
    if fixture != "timer":
        if fixture == "raised":
            check(most_rings == 8,"Dense rain did not use all eight ring slots")
            var before: Dictionary = stage.actor_pose("maple")
            check(not stage.place_actor("maple",Vector2i(40,75),12),"Accepted a fall outside the page")
            check(stage.actor_pose("maple") == before,"Invalid lift moved the tree")
            check(stage._composer.is_member(stage._actor_ids.maple),"Invalid lift used a spare")
            check(stage.place_actor("maple",Vector2i(40,75),11),"Rejected a valid lift")
        print("Matched %d samples, 500 random seeks, peak %d rings" % [playback.size(),most_rings])
        quit(1 if failures else 0)
        return
    for rate in [30,60,144]:
        stage.wet_pixels_seek(0)
        landed.clear()
        var steps := floori(stage.recipe.cycle_ms*rate/1000.)
        for k in steps: stage.advance(1./rate)
        stage.advance(stage.recipe.cycle_ms/1000.-steps/float(rate))
        check(landed.size() == 8,"Wrong event count at %d Hz" % rate)
    check(dry == var_to_bytes(stage.save_state().water),"Visual drops changed water")
    stage.wet_pixels_seek(0)
    landed.clear()
    stage._field.data.drops_move_water = true
    stage.journal = true
    stage.advance(.65)
    var wet := var_to_bytes(stage.save_state().water)
    check(wet != dry,"Enabled drop failed to disturb water")
    check(stage.seek_live(0.) and stage.seek_live(650.),"Journal could not rewind")
    check(wet == var_to_bytes(stage.save_state().water),"Journal changed physical impact")
    check(landed.size() == 1,"Journal duplicated a landing signal")
    print("Matched %d samples, 500 random seeks and eight landings at 30, 60 and 144 Hz" % playback.size())
    quit(1 if failures else 0)
