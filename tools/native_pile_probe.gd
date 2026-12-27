extends SceneTree

# This script runs with the *game* checkout as res://, not the primitive lab.
const Room := preload("res://levels/fixed_anchor.tscn")
const GroupTrial := preload("res://levels/group_trial.gd")
const HZ := 120
const BOOTSTRAP_COINS := 16
const JOLT := "physics/jolt_physics_3d/simulation/"

var room: Node3D
var group: GroupTrial
var coins: Array[RigidBody3D] = []
var player: RigidBody3D
var poses: FileAccess
var commands: FileAccess
var ticks_us := PackedInt64Array()
var steps := 0
var sample := 0
var first_engine_frame := -1
var last_usec := 0
var dt_min := INF
var dt_max := 0.0

func _initialize() -> void:
	physics_frame.connect(_start, CONNECT_ONE_SHOT)

func _start() -> void:
	var mode := OS.get_environment("MISTBORN_NATIVE_PUSH")
	var dir := OS.get_environment("MISTBORN_NATIVE_OUTPUT")
	var start_file := OS.get_environment("MISTBORN_NATIVE_TEMPLATE")
	var centers: Variant = JSON.parse_string(FileAccess.get_file_as_string(start_file))
	if mode not in ["off", "on"] or not dir.is_absolute_path() or not centers is Array or centers.size() < BOOTSTRAP_COINS:
		_fail("Expected the native replay runner's mode, output directory, and coin template")
		return
	var count: int = centers.size()
	room = Room.instantiate() as Node3D
	root.add_child(room)
	group = room.get("_group_trial") as GroupTrial
	steps = int(room.get("_steps"))
	if group.bodies.size() != BOOTSTRAP_COINS or Engine.physics_ticks_per_second != HZ or steps != roundi(GroupTrial.DURATION * HZ):
		_fail("Expected to start in the native 16-coin, 120 Hz contained benchmark")
		return
	room.set("_stress_gravity_only", mode == "off")
	player = room.get_node("Player") as RigidBody3D
	if count != BOOTSTRAP_COINS:
		# Keep the game's CLI cap. Use its own allocator and reset before the first tick.
		group.deactivate()
		group.activate(room, room.get_node("LooseCoin") as RigidBody3D, room.get_node("Block") as RigidBody3D, count, false)
		group.reset_cycle(player, 0, true)
	coins = group.bodies
	if coins.size() != count:
		_fail("Native group setup did not create the requested coin count")
		return
	player.position = GroupTrial.PILE_PLAYER_START
	player.reset_physics_interpolation()
	for i in range(coins.size()):
		var p: Array = centers[i]
		var coin := coins[i]
		coin.position = Vector3(float(p[0]), float(p[1]), float(p[2]))
		coin.reset_physics_interpolation()
	var floor_collider := room.get_node("GroupFloor/FloorShape") as CollisionShape3D
	if not floor_collider.shape is BoxShape3D or not floor_collider.global_basis.is_equal_approx(Basis.IDENTITY):
		_fail("Expected an axis-aligned native floor slab")
		return
	var floor_center := floor_collider.global_position
	if not is_zero_approx(floor_center.x) or not is_zero_approx(floor_center.z):
		_fail("Expected the slab centered horizontally at the room origin")
		return
	var floor := floor_collider.shape as BoxShape3D
	var shape := (coins[0].get_node("CoinShape") as CollisionShape3D).shape as CylinderShape3D
	for coin in coins:
		var own_shape := (coin.get_node("CoinShape") as CollisionShape3D).shape as CylinderShape3D
		if own_shape == null or own_shape.radius != shape.radius or own_shape.height != shape.height or coin.mass != coins[0].mass:
			_fail("Native coin bodies do not share the declared geometry and mass")
			return
	poses = FileAccess.open(dir.path_join("world.f32"), FileAccess.WRITE)
	commands = FileAccess.open(dir.path_join("authored-force.f32"), FileAccess.WRITE)
	if poses == null or commands == null:
		_fail("Could not open the native run's trace files")
		return
	print("NATIVE " + JSON.stringify({"kind": "settings", "push_mode": mode, "coins": coins.size(),
		"bootstrap_coins": BOOTSTRAP_COINS,
		"hz": HZ, "duration_s": GroupTrial.DURATION, "tail_s": GroupTrial.TAIL_S, "burn_s": GroupTrial.BURN_S,
		"engine": Engine.get_version_info().string, "debug_build": OS.is_debug_build(),
		"physics_engine": ProjectSettings.get_setting("physics/3d/physics_engine"),
		"max_linear_velocity_m_s": ProjectSettings.get_setting("physics/jolt_physics_3d/limits/max_linear_velocity"),
		"gravity_m_s2": room.get("gravity"), "run_limit_m_s": room.get("_run_limit"), "run_cap_n": room.get("_run_cap"),
		"floor_width_m": floor.size.x, "floor_depth_m": floor.size.z,
		"floor_top_y_m": floor_center.y + floor.size.y * 0.5, "floor_bottom_y_m": floor_center.y - floor.size.y * 0.5,
		"coin_radius_m": shape.radius, "coin_height_m": shape.height, "coin_mass_kg": coins[0].mass,
		"coin_ccd": coins[0].continuous_cd, "coin_sleep_enabled": coins[0].can_sleep,
		"player_mass_kg": player.mass, "player_initial_center_m": _xyz(player.global_position),
		"penetration_slop_m": ProjectSettings.get_setting(JOLT + "penetration_slop"),
		"speculative_contact_distance_m": ProjectSettings.get_setting(JOLT + "speculative_contact_distance"),
		"position_steps": ProjectSettings.get_setting(JOLT + "position_steps"),
		"velocity_steps": ProjectSettings.get_setting(JOLT + "velocity_steps"),
		"ccd_max_penetration_fraction": ProjectSettings.get_setting(JOLT + "continuous_cd_max_penetration"),
		"phase": "world state before the outgoing command; per-coin authored forces belong to the preceding interval"}))
	# Capture the placed state before either the room or the solver advances it.
	_observe()
	if sample == 1:
		call_deferred("_observe_following_frames")

func _observe_following_frames() -> void:
	physics_frame.connect(_observe)

func _observe() -> void:
	var now := Time.get_ticks_usec()
	var frame := Engine.get_physics_frames()
	if sample == 0:
		first_engine_frame = frame
	if int(room.get("_tick")) != sample or frame != first_engine_frame + sample:
		_fail("Native benchmark has a gap or repeated sample in its simulation clock")
		return
	var dt := room.get_physics_process_delta_time()
	if not is_equal_approx(dt, 1.0 / HZ) or not is_equal_approx(Engine.time_scale, 1.0):
		_fail("Unexpected physics step duration or time scale")
		return
	dt_min = minf(dt_min, dt)
	dt_max = maxf(dt_max, dt)
	if sample > 0:
		ticks_us.append(now - last_usec)
		var forces := group._forces
		if forces.size() != coins.size():
			_fail("Expected one native command per coin")
			return
		for force in forces:
			_store(commands, -force)
	last_usec = now
	if player.sleeping or player.freeze or not player.global_position.is_finite() or not player.linear_velocity.is_finite():
		_fail("Expected a finite, awake player state")
		return
	for coin in coins:
		if not coin.lock_rotation or not coin.global_basis.y.is_equal_approx(Vector3.UP) or coin.sleeping or coin.freeze:
			_fail("Coin footprint requires awake, upright cylinders")
			return
		_store(poses, coin.global_position)
		_store(poses, coin.linear_velocity)
	if sample == steps:
		physics_frame.disconnect(_observe)
		poses.close()
		commands.close()
		print("NATIVE " + JSON.stringify({"kind": "completed", "frames": sample + 1,
			"first_engine_frame": first_engine_frame, "last_engine_frame": frame,
			"dt_min_s": dt_min, "dt_max_s": dt_max, "tick_us": ticks_us}))
	sample += 1

func _store(file: FileAccess, vector: Vector3) -> void:
	file.store_float(vector.x)
	file.store_float(vector.y)
	file.store_float(vector.z)

func _xyz(vector: Vector3) -> Array[float]:
	return [vector.x, vector.y, vector.z]

func _fail(message: String) -> void:
	push_error(message)
	quit(2)
