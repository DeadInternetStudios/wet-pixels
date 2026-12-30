## The game owns movement. The generated child owns registration, weather and light.
extends Node

@onready var stage = $Stage
var x := 80.
var direction := 0
var lane := 0


func _ready() -> void:
    stage.set_process(false)
    stage.defer_updates = true
    lane = roundi(stage.actor_pose("courier").pivot.y)


func _physics_process(delta: float) -> void:
    var axis := int(Input.is_action_pressed("ui_right")) - int(Input.is_action_pressed("ui_left"))
    drive(axis, delta)


func drive(axis: int, delta: float) -> void:
    if not stage.playing:
        stage.advance(0.)
        return
    # The walk cycle moves the support point back two pixels per 80 ms cel.
    var next := clampf(x + axis * 25. * delta, 14., 146.)
    var moving := int(signf(next - x))
    x = next
    if moving != direction:
        if moving != 0: stage.flip_actor("courier", moving < 0)
        stage.play_actor("courier", "walk" if moving else "idle", true)
        stage.set_relative_wind("scarf", -moving * .45)
        stage.set_relative_wind("tail", -moving * .45)
        direction = moving
    stage.place_actor("courier", Vector2i(roundi(x), lane))
    stage.advance(delta)


func _unhandled_input(event: InputEvent) -> void:
    if event is InputEventKey and event.pressed and event.keycode == KEY_0:
        x = 80.
        direction = 0
        stage.play_actor("courier", "idle")
        stage.flip_actor("courier", false)
