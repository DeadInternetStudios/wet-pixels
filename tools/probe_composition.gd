## Run by verify_interaction.py. Exercise the real frame selector and the CPU copy of the pose pages.
extends SceneTree

var stage
var failed := false


func _initialize() -> void:
    run.call_deferred()


func check(ok: bool, label: String) -> void:
    if not ok:
        failed = true
        push_error(label)


func batching(spec: Dictionary) -> void:
    var actors := []
    for i: int in 3:
        var face := spec.duplicate(true)
        face.score.page = {"layer":int(i == 2), "at":[1 + 86 * (i % 2), 1]}
        actors.append(face)
    var recipe := {"surfaces":actors, "pages":{"size":[256,256], "layers":2}}
    var composer = stage.Compose.new(recipe, stage.ident.get_image())
    for i: int in 3:
        composer.pose(i,1)
        composer.pose(i,0)
    check(composer.flush() == 15 and composer.uploads == 2, "Batch dirty pages by layer")
    composer.pose(0,1)
    composer.pose(0,0)
    check(composer.flush() == 0 and composer.uploads == 2, "Cancel pending pose")
    composer.pose(1,1)
    composer.pose(0,2)
    check(composer.flush() == 10 and composer.uploads == 3, "One upload for two changed actors")


func run() -> void:
    var scene: PackedScene = load("res://stage.tscn")
    stage = scene.instantiate()
    root.add_child(stage)
    stage.set_process(false)
    stage.defer_updates = true
    if not stage.get("_composer"):
        push_error("No pose composer on the stage")
        quit(1)
        return
    var folder := OS.get_cmdline_user_args()[0]
    var pages := FileAccess.open(folder.path_join("pages.rgba"), FileAccess.WRITE)
    var actor := -1
    for i: int in stage.recipe.surfaces.size():
        if stage.recipe.surfaces[i].name == "maple": actor = i
    var spec: Dictionary = stage.recipe.surfaces[actor]
    batching(spec)
    var data: Dictionary = spec.score
    var offset := Vector2i(data.page.at[0], data.page.at[1])
    var cell := Vector2i(spec.cell[0], spec.cell[1])
    var layer := int(data.page.layer)
    var box := Color(8192 * (layer+1) + offset.x, offset.y, cell.x, cell.y)
    var states := []
    for k: int in 2:
        for i: int in data.pose.size():
            var pose: int = i if k == 0 else (i * 43 + 17) % data.pose.size()
            stage.wet_pixels_seek(0)
            stage.set_weather({"wind":float(floori(pose/12.)-3)/3.})
            var ms := 2640 + (pose%12)*110
            stage.wet_pixels_seek(ms)
            var held: Dictionary = stage.actor_pose("maple")
            check(held.frame == pose, "Wrong logical frame %d" % pose)
            check(stage._table.get_pixel(2,actor) == box, "Wrong page address in world table")
            var image: Image = stage._composer.images[layer]
            pages.store_buffer(image.get_region(Rect2i(offset,cell).grow(1)).get_data())
            var uploads: int = stage._composer.uploads
            stage.wet_pixels_seek(ms)
            check(stage._composer.flush() == 0 and stage._composer.uploads == uploads,
                "Repeated pose uploaded a layer")
            check(stage._composer.owner_at(actor,Vector2i(-1,0)).is_empty(), "Out of bounds pick")
            check(stage._composer.owner_at(actor,Vector2i.ZERO).is_empty(), "Picked a hole")
            var hit: Dictionary = stage._composer.owner_at(actor, Vector2i(18,27))
            check(not hit.is_empty(), "Missing painted leaf")
            if pose == 74:
                check(hit.part == "tips" and hit.source == Vector2i(16,27), "Wrong leaf identity")
                var picked: Dictionary = stage.explain(Vector2(114,28))
                check(picked.get("actor") == "maple" and picked.get("part") == "tips"
                    and picked.source == [16,27] and picked.pose == 74, "Wrong screen identity")
                check(stage.explain(Vector2(-1,28)).is_empty(), "Out of bounds screen pick")
            states.append([pose, hit.part, hit.source.x, hit.source.y, hit.address.x, hit.address.y])
    pages.close()
    var result := FileAccess.open(folder.path_join("owners.json"), FileAccess.WRITE)
    result.store_string(JSON.stringify(states))
    result.close()
    stage.free()
    quit(1 if failed else 0)
