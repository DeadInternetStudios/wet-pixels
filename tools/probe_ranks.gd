## Compare the live dirty rectangles with a full redraw from independently decoded member cells.
extends SceneTree

var stage
var cells := {}
var poses := {}
var originals: Array[Image] = []
var actors := PackedInt32Array()


func _initialize() -> void:
    run.call_deferred()


func load_cells(folder: String) -> void:
    var file := FileAccess.open(folder.path_join("cells.rgba"), FileAccess.READ)
    for rank: Dictionary in stage.recipe.faces:
        if not rank.has("members"): continue
        for id: int in rank.members:
            var actor: Dictionary = stage.recipe.surfaces[id]
            var size := Vector2i(actor.cell[0],actor.cell[1])
            cells[id] = []
            for frame in actor.frames:
                var bytes := file.get_buffer(4*size.x*size.y)
                cells[id].append(Image.create_from_data(size.x,size.y,false,Image.FORMAT_RGBA8,bytes))
            actors.append(id)
            poses[id] = 0
            stage._composer.pose(id, 0)
    for image: Image in stage._composer.images:
        originals.append(Image.create_empty(image.get_width(),image.get_height(),false,Image.FORMAT_RGBA8))
    stage._composer.flush()
    file.close()


func reference() -> bool:
    for page: Image in originals:
        page.fill(Color(0,0,0,0))
    for rank: Dictionary in stage.recipe.faces:
        if not rank.has("members"): continue
        var page: Dictionary = rank.score.page
        var offset := Vector2i(page.at[0], page.at[1])
        for i in rank.members.size():
            var id := int(rank.members[i])
            var image: Image = cells[id][poses[id]]
            var at := offset + Vector2i(rank.origins[i][0],rank.origins[i][1])
            var rect := Rect2i(Vector2i.ZERO,image.get_size())
            originals[page.layer].blit_rect_mask(image,image,rect,at)
    for layer in originals.size():
        if originals[layer].get_data() != stage._composer.images[layer].get_data(): return false
    return true


func compare_clocks() -> void:
    # The general actor resolver is still the reference for fixed banks in a shared plane.
    var general = load("res://stage.tscn").instantiate()
    root.add_child(general)
    general.set_process(false)
    general.defer_updates = true
    general._fixed_banks.clear()
    for ms: int in [0,109,110,440,2310,1932,5600,0,8773]:
        for sample in [stage,general]:
            if ms == 110: sample.set_weather({"wind":-.65},.08)
            if ms == 2310: sample.pose_actor("plant-1",320)
            if ms == 1932: sample.set_relative_wind("plant-2",.7)
            if ms == 5600:
                sample.set_weather({})
                sample.pose_actor("plant-1",-1)
                sample.set_relative_wind("plant-2",0.)
            sample.wet_pixels_seek(ms)
        for id: String in stage._actors:
            if stage.actor_pose(id) != general.actor_pose(id):
                push_error("Rank clock or registration differs on %s at %d" % [id,ms])
                break
        if stage._composer.images[0].get_data() != general._composer.images[0].get_data():
            push_error("Rank clock changed addresses at %d" % ms)
    general.free()


func spare_surfaces() -> void:
    stage.set_weather({"wind":-1.})
    stage.wet_pixels_seek(4900)
    if stage.explain(Vector2(3,240)).get("actor") != "plant-3":
        push_error("Unsigned bank must mirror around an off-center pivot")
    stage.set_weather({"wind":1.})
    stage.wet_pixels_seek(5600)
    if stage.explain(Vector2(12,240)).get("source") != [8,28]:
        push_error("Returning from unsigned reversal must restore the original address")
    if not stage.set_relative_wind("plant-1",-.8): push_error("Member wind")
    stage.pose_actor("plant-1",330)
    stage.wet_pixels_seek(5750)
    if stage._faces.size() != 6 or stage.actor_pose("plant-1").is_empty():
        push_error("Member clocks must not consume a spare")
    var before_light := 0.
    for patch: Array in stage._planes[3].frames[0].patches: before_light += patch[2]
    if not stage.place_actor("plant-0",Vector2i(240,264)): push_error("Place into a spare")
    stage.wet_pixels_seek(5750)
    if stage._faces.size() != 7 or stage.explain(Vector2(238,263)).get("actor") != "plant-0":
        push_error("No spare for placed actor")
    if stage.explain(Vector2(6,144)).get("actor") == "plant-0": push_error("Ghost in original rank")
    if not stage.flip_actor("plant-0",true) or not stage.set_surface_light("plant-0",.4):
        push_error("Repeated edits must reuse a spare")
    if not stage.set_surface_light("plant-1",.75): push_error("Light into a spare")
    stage.wet_pixels_seek(5800)
    if stage._faces.size() != 8 or stage.explain(Vector2(241,263)).get("source") != [8,28]:
        push_error("Wrong facing after demotion")
    if not is_equal_approx(stage._table.get_pixel(4,7).r,.75): push_error("Light lost on new surface")
    var after_light := 0.
    for patch: Array in stage._planes[3].frames[0].patches: after_light += patch[2]
    var member := 0.
    var actor: Dictionary = stage.recipe.surfaces[3]
    var score: Dictionary = actor.score
    for patch: Array in actor.frames[score.pose[int(score.levels*score.phases)]].patches:
        member += patch[2]
    if not is_equal_approx(before_light - after_light,member):
        push_error("Detached actor still contributes to its old rank's bounce light")
    var before: Dictionary = stage.actor_pose("plant-2")
    if stage.flip_actor("plant-2",true) or stage.place_actor("plant-2",Vector2i(12,245)):
        push_error("Exhausted spares must reject edits")
    stage.wet_pixels_seek(5800)
    if before != stage.actor_pose("plant-2"): push_error("Failed placement changed an actor")
    if not stage.reload(stage.recipe.duplicate(true)): push_error("Reload ranked stage")
    if stage._faces.size() != 8 or stage.explain(Vector2(241,263)).get("actor") != "plant-0":
        push_error("Reload lost the escaped actor")
    if not stage._composer.is_member(4): push_error("Expected an undisturbed third member")
    print("Checked member clocks, picking, two spares, exhaustion and reload")


func run() -> void:
    stage = load("res://stage.tscn").instantiate()
    root.add_child(stage)
    stage.set_process(false)
    stage.defer_updates = true
    compare_clocks()
    var folder := OS.get_cmdline_user_args()[0]
    load_cells(folder)
    if not reference():
        push_error("Initial full rank differs")
        quit(1)
        return
    for id: int in actors:
        var face: Dictionary = stage.recipe.surfaces[id]
        var x := int(face.left) + (11 if face.flip else 8)
        var found: Dictionary = stage.explain(Vector2(x,face.depth-1))
        if found.get("actor") != face.name or found.get("source") != [8,28]:
            push_error("Unmirrored address on %s: %s" % [face.name,found])
            quit(1)
            return
    var rng := RandomNumberGenerator.new()
    rng.seed = 18791
    var blits := 0
    for step: int in 1000:
        var count := 1 if not step else rng.randi_range(1,4)
        for j in count:
            var id := actors[rng.randi_range(0,actors.size()-1)]
            var delta := rng.randi_range(1,cells[id].size()-1)
            poses[id] = (poses[id] + delta) % cells[id].size()
            stage._composer.pose(id,poses[id])
        var changed: int = stage._composer.flush()
        if step == 0 and not (changed > 0 and changed <= 6):
            push_error("One two-part member touched %d blits, expected at most six" % changed)
            quit(1)
            return
        blits += changed
        if not reference():
            push_error("Rank differs on redraw %d, seed 18791" % step)
            quit(1)
            return
    print("Matched 1000 full redraws including page borders, %d clipped blits" % blits)
    spare_surfaces()
    stage.free()
    quit()
