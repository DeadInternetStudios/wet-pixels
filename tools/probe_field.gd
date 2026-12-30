## Compare reference poses to real playback, then visit the very same instants in a shuffled order.
extends SceneTree

var stage
var playback := {}


func _initialize() -> void:
    run.call_deferred()


func check_row(row: Array, replay: bool) -> bool:
    var ms := int(row[0])
    var resolved := {}
    for id: String in row[1]:
        var pose: Dictionary = stage.actor_pose(id)
        resolved[id] = pose
        if id == "leaf": continue  # Loose bodies have an independent, live clock.
        if int(row[1][id]) != pose.frame:
            push_error("At %d %s expected %d, saw %d" % [ms,id,row[1][id],pose.frame])
            return false
    for id: String in row[2]:
        if absf(stage.bend_of(id) - row[2][id]) > .000002:
            push_error("At %d, wrong bend of %s" % [ms,id])
            return false
    if absf(stage.wind_at(Vector2(150,65))-row[3]) > .000002:
        push_error("At %d, wrong raw wind" % ms)
        return false
    resolved.erase("leaf")
    if replay:
        if playback[ms] != resolved:
            push_error("Registration changed at %d" % ms)
            return false
    else:
        playback[ms] = resolved
    return true


func run() -> void:
    stage = load("res://stage.tscn").instantiate()
    root.add_child(stage)
    stage.set_process(false)
    stage.defer_updates = true
    if not stage.has_method("bend_of"):
        push_error("Missing field query")
        quit(1)
        return
    var folder := OS.get_cmdline_user_args()[0]
    var samples: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(folder))
    var previous := 0
    for row: Array in samples.play:
        var ms := int(row[0])
        stage.advance(float(ms-previous)/1000.)
        previous = ms
        if not check_row(row,false):
            quit(1)
            return
    for index: int in samples.seeks:
        var row: Array = samples.play[index]
        stage.wet_pixels_seek(int(row[0]))
        if not check_row(row,true):
            quit(1)
            return
    stage.wet_pixels_seek(0)
    var before: Dictionary = stage.actor_pose("tree-150")
    var reads: int = stage._field.reads
    for ms in range(1,10): stage.bend_of("tree-150",ms)
    if stage._field.reads != reads: push_error("Repeated reads inside one hold")
    stage.set_relative_wind("tree-150",.2)
    if absf(stage.bend_of("tree-150")-.25)>.000002: push_error("Relative wind lost in cache")
    stage.set_relative_wind("tree-150",0.)
    if stage.add_gust(0,150,-60.,1.) < 0: push_error("Live gust rejected")
    if stage.add_gust(0,150,0.,1.) != -1: push_error("Zero speed accepted")
    if stage.add_gust(0,150,-60.,1.,999) != -1: push_error("Missing shape accepted")
    if stage.bend_of("tree-150",1100) < .9: push_error("Live gust failed to arrive")
    if stage.bend_of("tree-30",1100) > .06: push_error("Live gust arrived too soon")
    if stage.bend_of("tree-150",12980) > .06: push_error("Live gust repeated")
    if stage.actor_pose("tree-150") != before: push_error("A wind query advanced playback")
    stage.wet_pixels_seek(1100)
    if stage.actor_pose("tree-150").frame != 82: push_error("Wrong live pose")
    print("Matched %d playback samples, 500 random seeks, live gusts and held poses" % playback.size())
    quit()
