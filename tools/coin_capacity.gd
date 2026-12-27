extends SceneTree

const Lab := preload("res://lab.gd")
const Room := preload("res://lab.tscn")
const TILE_M := 1.2
const MOUND_PITCH_M := 0.34
const MOUND_LEVELS := 4
const SETTLE_S := 0.1
const MEASURE_S := 1.5
const LOAD_START_S := 0.20
const LOAD_STOP_S := 0.45
const TOP_FORCE := Lab.COIN_LOAD

var layout := "stack"
var mode := "geometry"
var load_kind := "gravity"
var coin_count := 5
var hz := 120
var trace_path := ""
var screenshot_path := ""
var lab: Lab
var coins: Array[RigidBody3D] = []
var floor_shape: CollisionShape3D
var recorder: FileAccess
var last_step := 0
var step := -1
var settle_steps := 0
var settle_counter := 0
var load_first_step := 0
var load_end_step := 0
var started_usec := 0
var timing_samples := PackedInt64Array()
var title_label: Label
var highest_layer_count := 0
var load_coin_count := 0
var force_per_coin := Vector3.ZERO

func _initialize() -> void:
	if _parse_args(OS.get_cmdline_user_args()):
		Engine.physics_ticks_per_second = hz
		call_deferred("_run")

func _run() -> void:
	lab = Room.instantiate() as Lab
	root.add_child(lab)
	lab.set_physics_process(false)
	lab.set_process_unhandled_key_input(false)
	floor_shape = lab._floor.get_child(0) as CollisionShape3D
	if layout == "mound":
		_make_mound()
	else:
		var groups := int(coin_count / float(Lab.PILE_POSITIONS.size())) if layout == "grid" else 1
		var cols := ceili(sqrt(float(groups)))
		var rows := ceili(float(groups) / cols)
		_make_coins(groups, cols, rows)
		if layout == "grid":
			var floor_mesh := lab._floor.get_child(1) as MeshInstance3D
			var floor_size := Vector3(maxf(9.0, cols * TILE_M + 1.0), 0.25, maxf(7.0, rows * TILE_M + 1.0))
			(floor_shape.shape as BoxShape3D).size = floor_size
			(floor_mesh.mesh as BoxMesh).size = floor_size
	load_coin_count = 1 if load_kind == "top" else highest_layer_count if load_kind == "patch" else 0
	if load_coin_count > 0:
		force_per_coin = TOP_FORCE / float(load_coin_count)
	if mode == "watch":
		_prepare_view()
	settle_steps = roundi(SETTLE_S * hz)
	last_step = roundi(MEASURE_S * hz)
	load_first_step = roundi(LOAD_START_S * hz)
	load_end_step = roundi(LOAD_STOP_S * hz)
	if mode == "geometry":
		recorder = FileAccess.open(trace_path, FileAccess.WRITE)
		if recorder == null:
			_fail("Cannot open trace: " + trace_path)
			return
	elif mode == "timing":
		timing_samples.resize(last_step)
	physics_frame.connect(_sample_tick)

func _parse_args(args: PackedStringArray) -> bool:
	var options := {}
	for arg in args:
		if arg in ["--timing", "--watch"]:
			var flag := arg.trim_prefix("--")
			if options.has(flag):
				return _bad("Duplicate option: " + arg)
			options[flag] = ""
			continue
		if not arg.begins_with("--") or not arg.contains("="):
			return _bad("Expected --key=value arguments")
		var pair := arg.trim_prefix("--").split("=", false, 1)
		if pair.size() != 2 or pair[0].is_empty() or pair[1].is_empty() or options.has(pair[0]):
			return _bad("Malformed or duplicate option: " + arg)
		options[pair[0]] = pair[1]
	for key in options:
		if key not in ["layout", "coins", "hz", "load", "trace", "timing", "watch", "screenshot"]:
			return _bad("Unknown option: --" + key)
	if options.has("layout"):
		layout = options.layout
	if layout not in ["stack", "grid", "mound"]:
		return _bad("Expected --layout=stack, grid, or mound")
	if options.has("coins"):
		if not String(options.coins).is_valid_int():
			return _bad("--coins must be an integer of at least five")
		coin_count = int(options.coins)
	if coin_count < 5:
		return _bad("--coins must be an integer of at least five")
	if options.has("hz"):
		if not String(options.hz).is_valid_int():
			return _bad("--hz must be 120 or 240")
		hz = int(options.hz)
	if hz not in [120, 240]:
		return _bad("--hz must be 120 or 240")
	if options.has("load"):
		load_kind = options.load
	if load_kind not in ["gravity", "top", "patch"]:
		return _bad("--load must be gravity, top, or patch")
	if load_kind == "patch" and layout != "mound":
		return _bad("Patch load requires mound layout")
	var selected := ["trace", "timing", "watch"].filter(func(k): return options.has(k))
	if selected.size() != 1:
		return _bad("Specify exactly one of --trace, --timing, or --watch")
	if options.has("trace"):
		mode = "geometry"
		trace_path = options.trace
		if trace_path.is_relative_path():
			return _bad("--trace must be an absolute path")
	if options.has("timing"):
		if options.timing != "":
			return _bad("--timing takes no value")
		mode = "timing"
	if options.has("watch"):
		if options.watch != "":
			return _bad("--watch takes no value")
		mode = "watch"
	if options.has("screenshot"):
		screenshot_path = options.screenshot
		if mode != "watch" or screenshot_path.is_relative_path():
			return _bad("--screenshot requires --watch and an absolute path")
	if layout == "grid" and (load_kind != "gravity" or coin_count % 5 != 0):
		return _bad("Grid requires gravity and a coin count divisible by five")
	return true

func _make_coins(groups: int, cols: int, rows: int) -> void:
	for group in range(groups):
		var origin := Vector3((group % cols - (cols - 1) / 2.0) * TILE_M, 0.0,
			(floori(float(group) / cols) - (rows - 1) / 2.0) * TILE_M)
		for center in Lab.PILE_POSITIONS:
			_add_coin(center + origin)
	var top: Vector3 = Lab.PILE_POSITIONS.back()
	for i in range(coins.size(), coin_count):
		_add_coin(top + Vector3.UP * ((i + 1 - Lab.PILE_POSITIONS.size()) * 0.052))

func _make_mound() -> void:
	var side := 1
	while _mound_capacity(side) < coin_count:
		side += 1
	var remaining := coin_count
	var row_pitch := MOUND_PITCH_M * sqrt(3.0) * 0.5
	for k in range(mini(side, MOUND_LEVELS)):
		var layer_side := side - k
		var candidates: Array[Vector3i] = []
		for q in range(layer_side):
			for r in range(layer_side - q):
				var a := 3 * q - (layer_side - 1)
				var b := 3 * r - (layer_side - 1)
				candidates.append(Vector3i(a * a + a * b + b * b, q, r))
		candidates.sort_custom(func(left: Vector3i, right: Vector3i) -> bool:
			if left.x != right.x:
				return left.x < right.x
			if left.y != right.y:
				return left.y < right.y
			return left.z < right.z)
		var take := mini(remaining, candidates.size())
		remaining -= take
		if remaining == 0:
			highest_layer_count = take
		# Fill a partial layer from its center, and keep its innermost coin last for the point load.
		for i in range(take - 1, -1, -1):
			var q := candidates[i].y
			var r := candidates[i].z
			var x := MOUND_PITCH_M * (q + 0.5 * r + 0.5 * k - 0.5 * (side - 1))
			var z := row_pitch * (r + k / 3.0 - (side - 1) / 3.0)
			_add_coin(Vector3(x, 0.025 + 0.052 * k, z))
		if remaining == 0:
			break

func _mound_capacity(side: int) -> int:
	var total := 0
	for k in range(mini(side, MOUND_LEVELS)):
		var width := side - k
		total += (width * (width + 1)) >> 1
	return total

func _add_coin(center: Vector3) -> void:
	var color := Lab.TARGET_COLOR if coins.size() == coin_count - 1 else Lab.PLAYER_COLOR
	if mode == "watch" and load_kind == "patch" and coins.size() >= coin_count - highest_layer_count:
		color = Lab.TARGET_COLOR
	var body := lab._coin(center, true, color, false)
	body.name = "CapacityCoin%d" % (coins.size() + 1)
	coins.append(body)

func _prepare_view() -> void:
	root.title = "Mistborn · Coin support" if layout == "mound" else "Mistborn · Coin capacity"
	var controls := lab.get_node("HUD/Panel/Padding/Rows/Controls") as Control
	controls.hide()
	(lab.get_node("HUD/Panel/Padding/Rows/Title") as Label).text = "Coin Capacity · %s" % layout.capitalize()
	var instructions := lab.get_node("%Instructions") as Label
	var force := "800 N on one coin" if load_kind == "top" else "gravity only"
	if load_kind == "patch":
		force = "800 N total across %d top coins" % load_coin_count
	var layout_name := "one pile" if layout == "stack" else ("mound" if layout == "mound" else "five-coin groups")
	instructions.text = "%d coins · %s · %s" % [coin_count, layout_name, force]
	title_label = lab.get_node("%Readout") as Label
	var camera := lab.get_node("View") as Camera3D
	var floor_size := (floor_shape.shape as BoxShape3D).size
	var height := 0.0 if layout == "grid" else coins[-1].position.y
	var focus := Vector3.UP * (height * 0.48)
	camera.position = focus + Vector3(4.5, 5.8, 8.0)
	camera.look_at(focus)
	if layout == "stack":
		camera.size = maxf(4.0, height + 1.8)
	elif layout == "mound":
		var min_x := coins[0].position.x
		var max_x := min_x
		var min_z := coins[0].position.z
		var max_z := min_z
		for body in coins:
			min_x = minf(min_x, body.position.x)
			max_x = maxf(max_x, body.position.x)
			min_z = minf(min_z, body.position.z)
			max_z = maxf(max_z, body.position.z)
		camera.size = maxf(4.0, maxf(max_x - min_x, max_z - min_z) * 1.5 + 1.0)
	else:
		camera.size = maxf(floor_size.x, floor_size.z) * 1.16
	_update_readout(0.0)

func _sample_tick() -> void:
	if settle_counter < settle_steps:
		settle_counter += 1
		return
	if step < 0:
		step = 0
		_write_settings()
		if mode == "geometry":
			_write_frame()
		for body in coins:
			body.gravity_scale = 1.0
		if mode == "timing":
			started_usec = Time.get_ticks_usec()
		return
	step += 1
	if mode == "timing":
		var now := Time.get_ticks_usec()
		timing_samples[step - 1] = now - started_usec
		started_usec = now
	elif mode == "geometry":
		_write_frame()
	elif mode == "watch":
		_update_readout(float(step) / float(hz))
	if step >= last_step:
		_complete()
		return
	if load_coin_count > 0 and step >= load_first_step and step < load_end_step:
		for i in range(coins.size() - load_coin_count, coins.size()):
			coins[i].apply_central_force(force_per_coin)

func _write_frame() -> void:
	for body in coins:
		var p := body.global_position
		var v := body.linear_velocity
		recorder.store_float(p.x)
		recorder.store_float(p.y)
		recorder.store_float(p.z)
		recorder.store_float(v.x)
		recorder.store_float(v.y)
		recorder.store_float(v.z)

func _write_settings() -> void:
	var floor_size := (floor_shape.shape as BoxShape3D).size
	var coin := coins[0]
	var shape := (coin.get_child(0) as CollisionShape3D).shape as CylinderShape3D
	_emit({"kind":"settings", "layout":layout, "mode":mode, "load":load_kind, "coins":coin_count, "hz":hz,
		"engine":Engine.get_version_info().string, "gravity_m_s2":float(ProjectSettings.get_setting("physics/3d/default_gravity")),
		"coin_radius_m":shape.radius, "coin_height_m":shape.height, "coin_mass_kg":coin.mass, "floor_width_m":floor_size.x, "floor_depth_m":floor_size.z,
		"coin_rotation_locked":coin.lock_rotation, "coin_ccd":coin.continuous_cd, "coin_sleep_enabled":coin.can_sleep,
		"floor_top_y_m":floor_shape.global_position.y + 0.5 * floor_size.y,
		"floor_bottom_y_m":floor_shape.global_position.y - 0.5 * floor_size.y, "settle_s":SETTLE_S, "measure_s":MEASURE_S,
		"penetration_slop_m":ProjectSettings.get_setting("physics/jolt_physics_3d/simulation/penetration_slop", 0.02),
		"speculative_contact_distance_m":ProjectSettings.get_setting("physics/jolt_physics_3d/simulation/speculative_contact_distance", 0.02),
		"position_steps":ProjectSettings.get_setting("physics/jolt_physics_3d/simulation/position_steps", 2),
		"velocity_steps":ProjectSettings.get_setting("physics/jolt_physics_3d/simulation/velocity_steps", 10),
		"ccd_max_penetration_fraction":ProjectSettings.get_setting("physics/jolt_physics_3d/simulation/continuous_cd_max_penetration", 0.25),
		"load_start_s":LOAD_START_S, "load_stop_s":LOAD_STOP_S, "top_force_y_n":TOP_FORCE.y if load_coin_count > 0 else 0.0,
		"loaded_coin_count":load_coin_count,
		"first_loaded_coin_index":coins.size() - load_coin_count + 1 if load_coin_count > 0 else 0,
		"phase":"synchronized body state before outgoing command"})

func _complete() -> void:
	physics_frame.disconnect(_sample_tick)
	if recorder != null:
		recorder.flush()
		recorder.close()
	_emit({"kind":"completed", "frames":last_step + 1, "tick_us":timing_samples if mode == "timing" else []})
	if mode != "watch":
		quit()
	else:
		paused = true
		_update_readout(MEASURE_S)
		if not screenshot_path.is_empty():
			await RenderingServer.frame_post_draw
			var err := root.get_texture().get_image().save_png(screenshot_path)
			if err != OK:
				_fail("Cannot save screenshot: " + screenshot_path)

func _update_readout(elapsed: float) -> void:
	title_label.text = "Elapsed %.3f / %.3f s" % [elapsed, MEASURE_S]

func _emit(record: Dictionary) -> void:
	print("CAPACITY " + JSON.stringify(record))

func _bad(message: String) -> bool:
	push_error(message)
	quit(2)
	return false

func _fail(message: String) -> void:
	push_error(message)
	quit(2)
