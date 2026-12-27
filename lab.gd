extends Node3D

const CASES: Array[String] = ["play", "pair_central", "pair_raised", "floor_control", "floor_stick", "floor_slide", "floor_lift", "coin_drop", "coin_load", "coin_sphere", "coin_sphere_excluded", "pile_gravity", "pile_load"]
const LABELS: Array[String] = ["Play · push and pull", "Free pair · common line", "Free pair · raised line", "Floor · no push", "Floor · stick", "Floor · slide", "Floor · lift off", "Coin · drop", "Coin · prescribed load", "Coin · sphere press", "Coin · sphere press excluded", "Pile · gravity only", "Pile · prescribed top load"]
const LOADS := {
	"floor_control": Vector3.ZERO,
	"floor_stick": Vector3(3.0, -2.19, 0.0),
	"floor_slide": Vector3(9.0, -2.19, 0.0),
	"floor_lift": Vector3(0.0, 14.81, 0.0),
}
const RADIUS := 0.25
const FRICTION := 0.5
const SETTLE_S := 0.1
const MEASURE_S := 0.2
const COIN_MEASURE_S := 0.5
const COIN_RADIUS := 0.16
const COIN_HEIGHT := 0.05
const COIN_MASS := 0.005
const COIN_LOAD := Vector3(0.0, -800.0, 0.0)
const PILE_POSITIONS: Array[Vector3] = [Vector3(-0.19, 0.025, 0.0), Vector3(0.19, 0.025, 0.0), Vector3(0.0, 0.025, 0.36), Vector3(0.0, 0.077, 0.10), Vector3(0.0, 0.129, 0.10)]
const PILE_MEASURE_S := 0.75
const PILE_LOAD_START_S := 0.20
const PILE_LOAD_STOP_S := 0.45
const PAIR_KICK := Vector3(0.2, 0.0, 0.0)
const PLAYER_COLOR := Color(0.16, 0.7, 0.96)
const TARGET_COLOR := Color(1.0, 0.48, 0.13)

@onready var _actors: Node3D = $Actors
@onready var _picker: OptionButton = %Fixture
@onready var _instructions: Label = %Instructions
@onready var _readout: Label = %Readout

var _floor: StaticBody3D
var _player: RigidBody3D
var _target: RigidBody3D
var _pile: Array[RigidBody3D] = []
var _pile_load_first_step := 0
var _pile_load_end_step := 0
var _pending := "play"
var _fixture := ""
var _batch: Array[String] = []
var _emit_trace := false
var _finished := false
var _step := 0
var _last_step := 0
var _gravity := 0.0

func _ready() -> void:
	var selection := ""
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--lab="):
			selection = arg.trim_prefix("--lab=")
		elif arg.begins_with("--hz="):
			var rate := arg.trim_prefix("--hz=")
			if not rate.is_valid_int() or int(rate) not in [120, 240, 480]:
				_fail("Expected --hz=120, 240, or 480")
				return
			Engine.physics_ticks_per_second = int(rate)
	if selection != "":
		_emit_trace = true
		if selection == "all":
			_batch.assign(CASES.slice(1))
		elif selection == "piles":
			_batch.assign(["pile_gravity", "pile_load"])
		elif selection != "play" and CASES.has(selection):
			_batch.append(selection)
		else:
			_fail("Unknown experiment: " + selection)
			return
		_pending = _batch.pop_front()
	_gravity = float(ProjectSettings.get_setting("physics/3d/default_gravity"))
	$View.look_at(Vector3(0, 0.45, 0))
	_floor = StaticBody3D.new()
	_floor.name = "Floor"
	_floor.position.y = -0.125
	_add_box(_floor, Vector3(9.0, 0.25, 7.0), Color(0.28, 0.34, 0.43))
	_floor.physics_material_override = _surface()
	add_child(_floor)
	for title in LABELS:
		_picker.add_item(title)
	_picker.item_selected.connect(_select_fixture)
	(%Reset as Button).pressed.connect(_reset_fixture)

func _select_fixture(index: int) -> void:
	_pending = CASES[index]

func _reset_fixture() -> void:
	_select_fixture(_picker.selected)

func _unhandled_key_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo and event.physical_keycode == KEY_R:
		_reset_fixture()

func _physics_process(delta: float) -> void:
	if not _pending.is_empty():
		var next := _pending
		_pending = ""
		_start(next)
		return
	if _fixture == "play":
		_play(delta)
		return
	if _finished:
		return
	_step += 1
	if _step < 0:
		return
	if _step == 0:
		for body in _pile:
			body.gravity_scale = 1.0
	var pile_load_active := _fixture == "pile_load" and _step >= _pile_load_first_step and _step < _pile_load_end_step
	if _emit_trace:
		if _step == 0:
			_emit_settings(delta)
		_sample(delta, COIN_LOAD if pile_load_active else Vector3.ZERO)
	if _step == _last_step:
		_finished = true
		var v := _target.linear_velocity
		if _fixture.begins_with("pile_"):
			_readout.text = "%.3f s · top coin Y %.4f m · speed %.4f m/s" % [PILE_MEASURE_S, _target.global_position.y, v.length()]
		else:
			_readout.text = "%.3f s · target velocity (%.3f, %.3f, %.3f) m/s" % [COIN_MEASURE_S if _fixture.begins_with("coin_") else MEASURE_S, v.x, v.y, v.z]
		if not _batch.is_empty():
			_pending = _batch.pop_front()
		elif _emit_trace:
			get_tree().quit()
		return
	if _fixture.begins_with("pair_"):
		if _step == 0:
			_apply_pair(PAIR_KICK)
	elif _fixture.begins_with("coin_"):
		if _step == 0:
			_target.gravity_scale = 1.0
			if _player != null:
				_player.gravity_scale = 1.0
		if _fixture != "coin_drop":
			_target.apply_central_force(COIN_LOAD)
	elif not _pile.is_empty():
		if pile_load_active:
			_target.apply_central_force(COIN_LOAD)
	else:
		_target.apply_central_force(LOADS[_fixture])

func _start(id: String) -> void:
	for old in _actors.get_children():
		_actors.remove_child(old)
		old.queue_free()
	_fixture = id
	_player = null
	_pile.clear()
	_finished = false
	_step = -roundi(SETTLE_S * Engine.physics_ticks_per_second)
	_last_step = roundi(PILE_MEASURE_S * Engine.physics_ticks_per_second) if id.begins_with("pile_") else roundi((COIN_MEASURE_S if id.begins_with("coin_") else MEASURE_S) * Engine.physics_ticks_per_second)
	_picker.select(CASES.find(id))
	_readout.text = ""
	if id == "play":
		_player = _body("Player", Vector3(-1.0, RADIUS, 0), 2.0, false, true, PLAYER_COLOR)
		_target = _body("Metal", Vector3(1.0, RADIUS, 0), 1.0, true, true, TARGET_COLOR)
		_instructions.text = "WASD move   Space push   Q pull   R reset"
	elif id.begins_with("pair_"):
		_player = _body("Player", Vector3(-1, 1, 0), 2.0, true, false, PLAYER_COLOR)
		_target = _body("Metal", Vector3(1, 1.45 if id == "pair_raised" else 1.0, 0), 1.0, true, false, TARGET_COLOR)
		_instructions.text = "One equal/opposite kick · gravity and contacts off"
	elif id.begins_with("coin_"):
		var drop := id == "coin_drop"
		_target = _coin(Vector3(0, 0.65 if drop else COIN_HEIGHT * 0.5, 0), drop, TARGET_COLOR)
		if id == "coin_sphere" or id == "coin_sphere_excluded":
			_player = _sphere_player()
			if id == "coin_sphere_excluded":
				_player.add_collision_exception_with(_target)
				_target.add_collision_exception_with(_player)
		_instructions.text = "Coin · prescribed world load: (0, -800, 0) N" if not drop else "Coin · gravity release, no authored load"
	elif id.begins_with("pile_"):
		for i in range(PILE_POSITIONS.size()):
			var body := _coin(PILE_POSITIONS[i], true, TARGET_COLOR if i == 4 else PLAYER_COLOR, false)
			body.name = "PileCoin%d" % (i + 1)
			_pile.append(body)
		_target = _pile.back()
		_pile_load_first_step = roundi(PILE_LOAD_START_S * Engine.physics_ticks_per_second)
		_pile_load_end_step = roundi(PILE_LOAD_STOP_S * Engine.physics_ticks_per_second)
		_instructions.text = "Five locked cylinders · gravity release at t=0" if id == "pile_gravity" else "Five locked cylinders · (0, -800, 0) N on #5 during [0.20, 0.45) s"
	else:
		_target = _body("Load", Vector3(0, RADIUS, 0), 1.0, false, true, TARGET_COLOR)
		var force: Vector3 = LOADS[id]
		_instructions.text = "Prescribed world load: (%.2f, %.2f, 0) N" % [force.x, force.y]
	if id != "play":
		_readout.text = "Settling for 0.1 s · recording the next %.2f s" % (PILE_MEASURE_S if id.begins_with("pile_") else COIN_MEASURE_S if id.begins_with("coin_") else MEASURE_S)

func _coin(center: Vector3, hold_gravity: bool, color: Color, lock_horizontal := true) -> RigidBody3D:
	var body := RigidBody3D.new()
	body.name = "Coin"
	body.position = center
	body.mass = COIN_MASS
	body.gravity_scale = 0.0 if hold_gravity else 1.0
	body.lock_rotation = true
	body.axis_lock_linear_x = lock_horizontal
	body.axis_lock_linear_z = lock_horizontal
	body.continuous_cd = true
	body.can_sleep = false
	body.linear_damp_mode = RigidBody3D.DAMP_MODE_REPLACE
	body.angular_damp_mode = RigidBody3D.DAMP_MODE_REPLACE
	body.physics_material_override = _surface()
	body.max_contacts_reported = 8
	body.contact_monitor = true
	var shape := CylinderShape3D.new()
	shape.radius = COIN_RADIUS
	shape.height = COIN_HEIGHT
	var mesh := CylinderMesh.new()
	mesh.top_radius = COIN_RADIUS
	mesh.bottom_radius = COIN_RADIUS
	mesh.height = COIN_HEIGHT
	mesh.radial_segments = 32
	_add_geometry(body, shape, mesh, color)
	_actors.add_child(body)
	return body

func _sphere_player() -> RigidBody3D:
	var body := RigidBody3D.new()
	body.name = "Player"
	body.position = Vector3(0, 1.0, 0)
	body.mass = 70.0
	body.gravity_scale = 0.0
	body.axis_lock_linear_x = true
	body.axis_lock_linear_z = true
	body.lock_rotation = true
	body.can_sleep = false
	body.linear_damp_mode = RigidBody3D.DAMP_MODE_REPLACE
	body.angular_damp_mode = RigidBody3D.DAMP_MODE_REPLACE
	body.physics_material_override = _surface()
	body.max_contacts_reported = 8
	body.contact_monitor = true
	var shape := SphereShape3D.new()
	shape.radius = 0.25
	var mesh := SphereMesh.new()
	mesh.radius = 0.25
	mesh.height = 0.5
	mesh.radial_segments = 24
	mesh.rings = 12
	_add_geometry(body, shape, mesh, PLAYER_COLOR)
	_actors.add_child(body)
	return body

func _play(dt: float) -> void:
	if _player.position.y < -3.0 or _target.position.y < -3.0:
		_pending = "play"
		return
	var move := Vector3(int(Input.is_physical_key_pressed(KEY_D)) - int(Input.is_physical_key_pressed(KEY_A)),
		0, int(Input.is_physical_key_pressed(KEY_S)) - int(Input.is_physical_key_pressed(KEY_W)))
	if move != Vector3.ZERO:
		var flat_velocity := _player.linear_velocity * Vector3(1, 0, 1)
		_player.apply_central_force((move.normalized() * 3.0 - flat_velocity) * _player.mass * 9.0)
	var pull := Input.is_physical_key_pressed(KEY_Q)
	if not pull and not Input.is_physical_key_pressed(KEY_SPACE):
		return
	var offset := _target.global_position - _player.global_position
	var distance := offset.length()
	if distance == 0.0 or distance >= 8.0:
		return
	var direction := offset / distance * (-1.0 if pull else 1.0)
	var relative := (_target.linear_velocity - _player.linear_velocity).dot(direction)
	var inverse_mass := 1.0 / _target.mass + 1.0 / _player.mass
	var headroom := maxf(0.0, 6.0 - relative) / inverse_mass
	var funded := 180.0 * pow(1.0 / (1.0 + distance), 2) * (1.0 - smoothstep(6.0, 8.0, distance)) * dt
	_apply_pair(direction * minf(funded, headroom))

func _apply_pair(target_kick: Vector3) -> void:
	_player.apply_central_impulse(-target_kick)
	_target.apply_central_impulse(target_kick)

func _body(label: String, center: Vector3, mass_kg: float, sphere: bool, on_floor: bool, color: Color) -> RigidBody3D:
	var body := RigidBody3D.new()
	body.name = label
	body.position = center
	body.mass = mass_kg
	body.gravity_scale = 1.0 if on_floor else 0.0
	body.lock_rotation = on_floor and not sphere
	body.can_sleep = false
	body.linear_damp_mode = RigidBody3D.DAMP_MODE_REPLACE
	body.angular_damp_mode = RigidBody3D.DAMP_MODE_REPLACE
	body.physics_material_override = _surface()
	if on_floor:
		body.max_contacts_reported = 8
		body.contact_monitor = true
	else:
		body.collision_layer = 0
		body.collision_mask = 0
	if sphere:
		var shape := SphereShape3D.new()
		shape.radius = RADIUS
		var mesh := SphereMesh.new()
		mesh.radius = RADIUS
		mesh.height = RADIUS * 2.0
		mesh.radial_segments = 24
		mesh.rings = 12
		_add_geometry(body, shape, mesh, color)
	else:
		_add_box(body, Vector3.ONE * (RADIUS * 2.0), color)
	_actors.add_child(body)
	return body

func _add_box(body: PhysicsBody3D, size: Vector3, color: Color) -> void:
	var shape := BoxShape3D.new()
	shape.size = size
	var mesh := BoxMesh.new()
	mesh.size = size
	_add_geometry(body, shape, mesh, color)

func _add_geometry(body: PhysicsBody3D, shape: Shape3D, mesh: PrimitiveMesh, color: Color) -> void:
	var collider := CollisionShape3D.new()
	collider.shape = shape
	body.add_child(collider)
	var material := StandardMaterial3D.new()
	material.albedo_color = color
	mesh.material = material
	var visual := MeshInstance3D.new()
	visual.mesh = mesh
	body.add_child(visual)

func _surface() -> PhysicsMaterial:
	var material := PhysicsMaterial.new()
	material.friction = FRICTION
	material.bounce = 0.0
	return material

func _emit_settings(dt: float) -> void:
	var coin := _fixture.begins_with("coin_")
	var force: Vector3 = COIN_LOAD if coin and _fixture != "coin_drop" else LOADS.get(_fixture, Vector3.ZERO)
	_emit({"kind": "settings", "dt_s": dt, "engine": Engine.get_version_info().string,
		"measure_s": PILE_MEASURE_S if _fixture.begins_with("pile_") else COIN_MEASURE_S if coin else MEASURE_S, "settle_s": SETTLE_S,
		"radius_m": COIN_RADIUS if coin or _fixture.begins_with("pile_") else RADIUS, "friction": FRICTION,
		"gravity_m_s2": 0.0 if _fixture.begins_with("pair_") else _gravity,
		"target_mass_kg": _target.mass,
		"player_mass_kg": _player.mass if _player != null else 0.0,
		"force_n": _xyz(Vector3.ZERO if _fixture == "pile_gravity" else COIN_LOAD if _fixture == "pile_load" else force),
		"target_impulse_ns": _xyz(PAIR_KICK if _fixture.begins_with("pair_") else Vector3.ZERO),
		"target_half_height_m": COIN_HEIGHT * 0.5 if coin or _fixture.begins_with("pile_") else null,
		"floor_bottom_y_m": -0.25,
		"target_ccd": _target.continuous_cd,
		"player_target_collision_excluded": _fixture == "coin_sphere_excluded",
		"penetration_slop_m": ProjectSettings.get_setting("physics/jolt_physics_3d/simulation/penetration_slop", 0.02),
		"speculative_contact_distance_m": ProjectSettings.get_setting("physics/jolt_physics_3d/simulation/speculative_contact_distance", 0.02),
		"position_steps": ProjectSettings.get_setting("physics/jolt_physics_3d/simulation/position_steps", 2),
		"velocity_steps": ProjectSettings.get_setting("physics/jolt_physics_3d/simulation/velocity_steps", 10),
		"coin_count": 5 if _fixture.begins_with("pile_") else null,
		"load_start_s": PILE_LOAD_START_S if _fixture == "pile_load" else null,
		"load_stop_s": PILE_LOAD_STOP_S if _fixture == "pile_load" else null,
		"loaded_coin_index": 5 if _fixture == "pile_load" else null,
		"ccd_max_penetration_fraction": ProjectSettings.get_setting("physics/jolt_physics_3d/simulation/continuous_cd_max_penetration", 0.25),
		"frame": "Godot world; positive Y up; slab top at Y=0",
		"phase": "synchronized body state before the outgoing command; exact Jolt report application time unknown"})

func _sample(dt: float, pile_force: Vector3) -> void:
	if not _pile.is_empty():
		var coins: Array[Dictionary] = []
		for body in _pile:
			var state := _state(body)
			state["contacts"] = _contact_reports(body)
			coins.append(state)
		_emit({"kind": "sample", "step": _step, "time_s": _step * dt, "coins": coins,
			"outgoing_top_force_n": _xyz(pile_force)})
	else:
		_emit({"kind": "sample", "step": _step, "time_s": _step * dt,
			"target": _state(_target), "player": _state(_player) if _player != null else null,
			"contacts": _contact_reports(_target)})

func _contact_reports(body: RigidBody3D) -> Variant:
	var state := PhysicsServer3D.body_get_direct_state(body.get_rid())
	if state == null:
		return null
	var reports: Array[Dictionary] = []
	for i in range(state.get_contact_count()):
		var collider := state.get_contact_collider_object(i) as Node
		if collider != null and (collider == _floor or collider == _player or _pile.has(collider)):
			reports.append({"collider": String(collider.name),
				"point_reported_m": _xyz(state.get_contact_local_position(i)),
				"normal_reported": _xyz(state.get_contact_local_normal(i)),
				"point_velocity_reported_m_s": _xyz(state.get_contact_local_velocity_at_position(i)),
				"impulse_reported_ns": _xyz(state.get_contact_impulse(i))})
	return reports

func _state(body: RigidBody3D) -> Dictionary:
	return {"position_m": _xyz(body.global_position), "velocity_m_s": _xyz(body.linear_velocity),
		"angular_velocity_rad_s": _xyz(body.angular_velocity)}

func _xyz(v: Vector3) -> Array[float]:
	return [v.x, v.y, v.z]

func _emit(row: Dictionary) -> void:
	row["case"] = _fixture
	row["hz"] = Engine.physics_ticks_per_second
	print("LAB " + JSON.stringify(row))

func _fail(message: String) -> void:
	push_error(message)
	set_physics_process(false)
	get_tree().quit(2)
