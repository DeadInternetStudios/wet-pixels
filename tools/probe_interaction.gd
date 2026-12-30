## Headless checks against the generated first room, run by verify_interaction.py.
extends SceneTree

var stage
var game
var report := {"passed":true, "checks":[]}
const DT := 1./60.
const P := Vector2(63,79)
const Shallows = preload("res://addons/wet_pixels/stage_shallows.gd")


func _initialize() -> void:
    run.call_deferred()


func check(ok: bool, label: String) -> void:
    if ok:
        report.checks.append(label)
    else:
        report.passed = false
        push_error(label)


func state(wet: float, cover: float, wind := 0.) -> void:
    stage.set_weather({"rain":0., "wet":wet, "cover":cover, "snow":0., "wind":wind})
    stage.reset_interactions()
    stage.wet_pixels_seek(0)


func panels() -> void:
    report.rows = []
    report.maple = []
    for ms in [0,240,740,2400,8300,0]:
        stage.wet_pixels_seek(ms)
        report.maple.append([ms,stage.actor_pose("maple").frame])
        var tail: Dictionary = stage.actor_pose("tail")
        var slot := 0
        for i in stage.recipe.surfaces.size():
            if stage.recipe.surfaces[i].name == "tail":
                slot = absi(roundi(stage._table.get_pixel(1,i).a))
        var shifts := []
        for y in 7:
            shifts.append(roundi(stage._table.get_pixel(y>>2,slot)[y%4]))
        report.rows.append([ms,shifts])
        check(tail.pivot == Vector3(77,68,7), "fixed tail seam at %d" % ms)
        check(tail.sockets.tip.x == 74 + shifts[6], "tip matches displaced ink at %d" % ms)
    stage.set_weather({"wind":1.})
    stage.set_fabric_wetness("tail",0.)
    stage.wet_pixels_seek(2100)
    var dry: Vector3 = stage.actor_pose("tail").sockets.tip
    stage.set_fabric_wetness("tail",1.)
    stage.wet_pixels_seek(2100)
    var wet: Vector3 = stage.actor_pose("tail").sockets.tip
    check(dry.x > wet.x and wet.x >= 74., "a soaked panel bends less")
    stage.set_relative_wind("tail",-1.)
    stage.wet_pixels_seek(2100)
    check(stage.actor_pose("tail").sockets.tip.x == 74., "relative wind cancels breeze")
    stage.set_fabric_wetness("tail",-1.)
    stage.set_relative_wind("tail",0.)
    stage.set_weather({})
    stage.wet_pixels_seek(0)


func lamp_position(index: int) -> Vector3:
    var lamp: Color = stage._table.get_pixel(0,stage.MAX_FACES+index)
    return Vector3(lamp.r,lamp.b*stage.S,lamp.g*stage.C)


func holds_lamp() -> bool:
    var wick: Vector3 = stage.actor_pose("lantern").sockets.wick
    return lamp_position(0).is_equal_approx(wick+Vector3(0,1,1))


func registration() -> void:
    var idle: Dictionary = stage.actor_pose("courier")
    check(idle.clip == "idle" and idle.pivot == Vector3(80,69,0), "idle registration")
    check(idle.contacts.near == Vector3(78,69,0), "idle contact")
    check(idle.sockets.hand == Vector3(86,69,7), "idle hand")
    check(stage.actor_pose("lantern").pivot == Vector3(86,70,8), "projected socket depth")
    check(holds_lamp() and lamp_position(0).is_equal_approx(Vector3(89,71,4)), "light at wick")
    check(lamp_position(1).is_equal_approx(Vector3(30,67,19)), "light at wall fitting")
    stage._grab_light(Vector2(89,67))
    check(stage._drag == -1, "carried light resists direct drag")
    check(not stage.move_light("flame",Vector2(12,65),8.), "cannot detach wick")
    check(not stage.move_light("missing",Vector2.ZERO,1.), "unknown light")
    check(stage.set_light("flame",Color.RED,1.,48.), "tune wick")
    check(stage.actor_pose("missing").is_empty(), "missing actor")
    game.drive(-1,.08)
    var left: Dictionary = stage.actor_pose("courier")
    var held: Dictionary = stage.actor_pose("lantern")
    check(left.pivot == Vector3(78,69,0) and left.flipped, "walk left around the same pivot")
    check(left.frame == 1 and left.ms == 80 and left.clip == "walk", "clip local timing")
    check(left.sockets.hand == Vector3(72,69,8), "mirrored socket")
    check(left.contacts.near == Vector3(77,69,0), "mirrored moving foot")
    check(left.boxes.body == Rect2(73,49,10,20), "screen box")
    check(held.pivot == Vector3(72,70,9) and held.flipped, "held prop follows facing")
    check(holds_lamp() and lamp_position(0).is_equal_approx(Vector3(69,71,5)), "mirrored wick with override")
    stage.restore_light("flame")
    game.drive(1,.02)
    var right: Dictionary = stage.actor_pose("courier")
    check(not right.flipped and not stage.actor_pose("lantern").flipped, "prop turns back")
    check(holds_lamp(), "lamp follows the turn on the same tick")
    check(right.frame == 0 and right.events == ["plant"], "plant event")
    right.events.clear()
    right.sockets.clear()
    check(stage.actor_pose("courier").events == ["plant"] and
        stage.actor_pose("courier").sockets.has("hand"), "independent snapshot")
    game.drive(0,.01)
    check(stage.actor_pose("courier").clip == "idle", "game stops walking")
    stage.place_actor("courier", Vector2i(80,76), 12)
    stage.advance(0.)
    check(holds_lamp(), "redraw follows lifted wick")


func rooted_wind() -> void:
    stage.set_weather({})
    stage.wet_pixels_seek(0)
    var time := 440
    for gust in [-1,0,1]:
        stage.set_weather({"wind":float(gust)})
        time += 3960
        stage.wet_pixels_seek(time)
        var tree: Dictionary = stage.actor_pose("maple")
        check(not tree.flipped and tree.sockets.root == Vector3(150,65,0), "fixed root in wind %d" % gust)
        check(tree.sockets.spray == Vector3(109+4*gust,65,36+absi(gust)), "canopy follows wind %d" % gust)
        if gust == 0:
            stage.wet_pixels_seek(time+660)
            check(stage.actor_pose("maple").sockets.spray == tree.sockets.spray, "no flutter in calm air")
    stage.set_weather({})


func volume() -> float:
    var total := 0.
    for y in range(58,96):
        for x in 160:
            var water: float = stage.surface_at(Vector2(x,y)).water
            if not is_finite(water) or water < 0.:
                check(false, "negative or nonfinite water")
                return -1.
            total += water
    return total


func water_trial(split: bool) -> Array:
    state(1.,0.)
    var total := volume()
    check(total > 4000., "positive water volume")
    check(stage.footstep(P), "wet step")
    check(stage.surface_at(P).water < .75, "step makes trough")
    check(stage.surface_at(P+Vector2(4,0)).water > 1., "neighbor receives displaced water")
    var a := Vector3(51,80,0)
    var b := Vector3(110,80,0)
    check(not stage.sweep_surface(a+Vector3(0,0,6),b+Vector3(0,0,6)), "high sweep misses")
    check(stage.sweep_surface(a,b), "low sweep contacts")
    # Edge impulses include the last row, corners and a roof boundary.
    stage.footstep(Vector2(159,95),1.7)
    stage.footstep(Vector2(0,58),1.4,-1)
    stage.footstep(Vector2(44,69),1.2,-1)
    check(stage.footstep(Vector2(43,79)), "wet pavement in front of the eave")
    check(not stage.footstep(Vector2(-1,58)), "outside patch")
    check(stage.surface_at(Vector2(160,59)).is_empty(), "half-open bounds")
    if split:
        for i in 12: stage.advance(DT)
    else:
        stage.advance(.2)
    var after := volume()
    report.volume = [total,after]
    check(absf(total-after)<.0001, "conserved water including edges")
    check(stage.surface_at(Vector2(43,69)).water == 0., "no leaks under the roof")
    var here: Dictionary = stage.surface_at(P)
    check(here.velocity.length() > .001, "current after impact")
    return [here, stage.surface_at(Vector2(79,81)),stage.actor_pose("leaf").pivot]


func barriers() -> void:
    # A nonuniform bed, a dry seam and partial edge tiles. An impact on
    # either side must preserve both basins independently, even on sleep.
    var size := Vector2i(51,19)
    var bed := PackedByteArray()
    bed.resize(size.x*size.y*2)
    for y in size.y:
        for x in size.x:
            var i := y*size.x+x
            bed[2*i] = 3
            bed[2*i+1] = 0 if x == 31 else 40+(i*83)%216
    var field := Shallows.new(size,bed)
    var error := 0.
    var quiet := false
    for t in 420:
        if t in [0,20,40]:
            for x in [1,16,30,31,33,48,51]:
                field.displace(Vector2i(x,8+t%3),1.2,Vector2i.RIGHT,5)
        if not field.integrate() and t > 40:
            quiet = true
            break
        if t%11 != 0: continue
        var volumes := [0.,0.]
        for i in field.wet.size():
            var change: float = field.ink[i*4]
            if not is_finite(change) or field.wet[i]+change < 0. or (field.wet[i] == 0. and change != 0.):
                check(false,"invalid transport at a dry seam")
                return
            volumes[int(i%field.stride > 32)] += change
        error = maxf(error,maxf(absf(volumes[0]),absf(volumes[1])))
    report.basin_error = error
    check(error < .0001,"conserved volumes across a dry seam")
    check(quiet,"water settles and stops processing")


func snow() -> void:
    state(0.,1.,-1.)
    var roof := Vector2(43,69)
    check(stage.surface_at(roof).covered, "under eave")
    stage.footstep(roof)
    stage.set_weather({"wind":1.})
    stage.advance(DT)
    check(stage.surface_at(roof).covered and stage.surface_at(roof).pressure == 0., "fixed shelter")
    var street := Vector2(43,79)
    stage.footstep(street)
    check(stage.surface_at(street).pressure > 0., "the street receives tracks in front of the eave")
    stage.footstep(P)
    var print_depth: float = stage.surface_at(P).pressure
    check(print_depth > 0. and stage.surface_at(P+Vector2(1,2)).bank > 0., "compaction and bank")
    stage.sweep_surface(Vector3(-300,91,0),Vector3(1200,91,0))
    check(stage.surface_at(Vector2(158,91)).pressure > 0., "clipped stroke reaches far edge")
    stage.sweep_surface(Vector3(140,72,35),Vector3(140,72,-5))
    check(stage.surface_at(Vector2(140,72)).pressure > .9, "fast vertical cut reaches the bed")
    stage.set_weather({"wind":0., "wet":1., "cover":0.})
    stage.wet_pixels_seek(8000)
    stage.wet_pixels_seek(0)
    stage.advance(60.)
    stage.set_weather({"cover":1., "wet":0.})
    check(stage.surface_at(P).pressure == print_depth, "track survives redraws, thaw and a minute")
    stage.reset_interactions()
    check(stage.surface_at(P).pressure == 0., "deliberate surface reset")
    stage.place_actor("courier", Vector2i(80,76))
    stage.play_actor("courier","walk",true)
    stage.pose_actor("courier",0)
    stage.advance(0.)
    check(stage.surface_at(Vector2(83,76)).pressure == 0., "redraw does not plant")
    stage.advance(DT)
    check(stage.surface_at(Vector2(83,76)).pressure > 0., "automatic plant")
    stage.place_actor("courier",Vector2i(55,76))
    stage.advance(.1)
    check(stage.surface_at(Vector2(58,76)).pressure == 0., "held contact does not drag")
    stage.pose_actor("courier",320)
    stage.advance(DT)
    check(stage.surface_at(Vector2(58,76)).pressure > 0., "other foot plants")
    stage.place_actor("courier",Vector2i(120,76),12)
    stage.pose_actor("courier",0)
    stage.advance(DT)
    check(stage.surface_at(Vector2(123,76)).pressure == 0., "airborne foot misses")


func loose_sprite() -> void:
    state(0.,0.)
    stage.advance(4.)
    var leaf: Dictionary = stage.actor_pose("leaf")
    var p: Vector3 = leaf.pivot
    check(p.z == 0. and leaf.frame == 0, "leaf settled on its rest frame")
    stage.advance(1.)
    check(stage.actor_pose("leaf").pivot == p, "resting leaf persists")
    stage.footstep(Vector2(p.x,p.y))
    stage.advance(.1)
    check(stage.actor_pose("leaf").pivot.z > 0., "foot lifts the leaf")
    stage.advance(4.)
    p = stage.actor_pose("leaf").pivot
    stage.set_weather({"wet":1., "wind":1., "rain":1.})
    stage.advance(1.2)
    var q: Vector3 = stage.actor_pose("leaf").pivot
    check(q.z == 0. and q.x > p.x, "wind floats a wet leaf")
    stage.sweep_surface(q-Vector3(8,0,0), q+Vector3(8,0,0))
    stage.advance(.1)
    check(stage.actor_pose("leaf").pivot.z > 0., "sweep lifts the leaf")
    stage.reset_interactions()
    stage.advance(0.)
    check(stage.actor_pose("leaf").pivot == Vector3(104,76,43), "reset restores release point")


func run() -> void:
    game = load("res://play.tscn").instantiate()
    game.process_mode = Node.PROCESS_MODE_DISABLED
    root.add_child(game)
    stage = game.get_node("Stage")
    panels()
    registration()
    var one := water_trial(false)
    var many := water_trial(true)
    check(one == many, "fixed step independent of display rate")
    barriers()
    snow()
    loose_sprite()
    rooted_wind()
    var file := FileAccess.open(OS.get_cmdline_user_args()[0],FileAccess.WRITE)
    file.store_string(JSON.stringify(report,"  ")+"\n")
    file.close()
    quit(0 if report.passed else 1)
