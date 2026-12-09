# Имитационная модель · demo

## Идентификаторы

| Поле | Значение |
| --- | --- |
| проект | demo |
| iml_id | IML-T-01-36a1 |
| schema_version | 1.0 |
| территорий | 3 |
| хэш определения | sha256:b3ea33ef8f05c11484389089994205f9d3af9981121a61aad0fc2dcc950fa7e9 |
| seed | 42 |

## Территория T-01

| Поле | Значение |
| --- | --- |
| source_profile_hash | sha256:d84e24dd94450ac0a7bc0bed14943987c892f4dfaba28ae595a70ba181b5a3e7 |
| хэш определения | sha256:a01b26d92dc1ccc290114ffd14227bd08d9ed8f61d5bbf8ee6684845637f2ba7 |
| ключей | 9 |

### Ключи

| Ключ | Параметр | Класс | Проекция | Элемент мира | Категория | Ассет | Правило | Преобразование | Динамика | Примечание |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| building_floors_range | П-03 | C | building_floors_range | — | — | — | derived | identity | — | автоматически |
| buildings_per_zone_range | П-02 | C | buildings_per_zone_range | — | — | — | derived | identity | — | автоматически |
| equipment_height_range | П-05 | C | equipment_height_range | — | — | — | derived | identity | — | автоматически |
| outdoor_equipment_count_range | П-04 | C | outdoor_equipment_count_range | — | — | — | derived | identity | — | автоматически |
| tree_density_range | П-06 | C | tree_density_range | — | — | — | derived | identity | — | автоматически |
| tree_height_range | П-07 | C | tree_height_range | — | — | — | derived | identity | — | автоматически |
| water_bodies_count | П-08 | C | water_bodies_count | — | — | — | derived | identity | — | автоматически |
| wind_speed_mps | П-09 | — | wind_speed_mps | — | — | — | derived | identity | — | автоматически |
| zone_partition_count | П-01 | C | zone_partition_count | — | — | — | derived | identity | — | автоматически |

### Сводка

- всего ключей: 9
- сопоставлено: 9
- не сопоставлено: 0
- ручных: 0
- ошибок: 0

## Территория T-02

| Поле | Значение |
| --- | --- |
| source_profile_hash | sha256:f126bda6a6626dfcd09a29f61c1f5a9a1d3cc27c8294b1598b1acb19b98eca77 |
| хэш определения | sha256:1a3d4e1cef1b2366189d1a6e242df3ba3c26eb6b939b26d4841917f668f6b05f |
| ключей | 123 |

### Ключи

| Ключ | Параметр | Класс | Проекция | Элемент мира | Категория | Ассет | Правило | Преобразование | Динамика | Примечание |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| anomaly_injection_profile | П-39 | E | anomaly_injection_profile | — | — | — | derived | identity | — | автоматически |
| asset_library_root | П-19 | C | asset_library_root | — | — | — | derived | identity | — | автоматически |
| asset_library_root.2 | П-15 | C | asset_library_root | — | — | — | manual | — | — | не сопоставлено |
| backend_coordination_mode | П-27 | M | backend_coordination_mode | — | — | — | derived | identity | — | автоматически |
| base_station_count | П-49 | E | base_station_count | — | — | — | derived | identity | — | автоматически |
| building_floors_range | П-14 | C | building_floors_range | — | — | — | derived | identity | — | автоматически |
| building_footprint_rectangularness | П-14 | C | building_footprint_rectangularness | — | — | — | derived | identity | — | автоматически |
| buildings_per_zone_range | П-14 | C | buildings_per_zone_range | — | — | — | derived | identity | — | автоматически |
| cable_channels_count_range | П-12 | C | cable_channels_count_range | — | — | — | derived | identity | — | автоматически |
| charging_station_count | П-54 | C | charging_station_count | — | — | — | derived | identity | — | автоматически |
| cloudiness_range | П-60 | E | cloudiness_range | — | — | — | derived | identity | — | автоматически |
| comm_link_profile | П-53 | E | comm_link_profile | — | — | — | derived | identity | — | автоматически |
| comm_shadow_zones | П-55 | C | comm_shadow_zones | — | — | — | derived | identity | — | автоматически |
| comm_windows | П-72 | M | comm_windows | — | — | — | derived | identity | — | автоматически |
| constraints_geofence | П-37 | M | constraints_geofence | — | — | — | derived | identity | — | автоматически |
| corporate_integration_enabled | П-05 | M | corporate_integration_enabled | — | — | — | derived | identity | — | автоматически |
| custom_assets_enabled | П-46 | M | custom_assets_enabled | — | — | — | derived | identity | — | автоматически |
| custom_assets_enabled.2 | П-19 | C | custom_assets_enabled | — | — | — | manual | — | — | не сопоставлено |
| custom_assets_enabled.3 | П-25 | C | custom_assets_enabled | — | — | — | manual | — | — | не сопоставлено |
| custom_assets_enabled.4 | П-41 | C | custom_assets_enabled | — | — | — | manual | — | — | не сопоставлено |
| drone_model_type | П-49 | E | drone_model_type | — | — | — | derived | identity | — | автоматически |
| edo_endpoint | П-43 | M | edo_endpoint | — | — | — | derived | identity | — | автоматически |
| equipment_class_weights | П-20 | C | equipment_class_weights | — | — | — | derived | identity | — | автоматически |
| equipment_class_weights.2 | П-03 | E | equipment_class_weights | — | — | — | manual | — | — | не сопоставлено |
| equipment_class_weights.3 | П-10 | C | equipment_class_weights | — | — | — | manual | — | — | не сопоставлено |
| equipment_height_range | П-16 | C | equipment_height_range | — | — | — | derived | identity | — | автоматически |
| fixed_step_size | П-22 | E | fixed_step_size | — | — | — | derived | identity | — | автоматически |
| geo_polygon_points | П-06 | C | geo_polygon_points | — | — | — | derived | identity | — | автоматически |
| humidity_range | П-57 | E | humidity_range | — | — | — | derived | identity | — | автоматически |
| indoor_equipment_count_range | П-15 | C | indoor_equipment_count_range | — | — | — | derived | identity | — | автоматически |
| industrial_protocol | П-44 | M | industrial_protocol | — | — | — | derived | identity | — | автоматически |
| jitter_range_ms | П-63 | E | jitter_range_ms | — | — | — | derived | identity | — | автоматически |
| jitter_range_ms.2 | П-53 | E | jitter_range_ms | — | — | — | manual | — | — | не сопоставлено |
| latency_range_ms | П-53 | E | latency_range_ms | — | — | — | derived | identity | — | автоматически |
| latitude | П-59 | E | latitude | — | — | — | derived | identity | — | автоматически |
| longitude | П-59 | E | longitude | — | — | — | derived | identity | — | автоматически |
| magistral_density_range | П-12 | C | magistral_density_range | — | — | — | derived | identity | — | автоматически |
| magistral_density_range.2 | П-03 | E | magistral_density_range | — | — | — | manual | — | — | не сопоставлено |
| mission_approval_mode | П-27 | M | mission_approval_mode | — | — | — | derived | identity | — | автоматически |
| object_anomalies_count_range | П-23 | E | object_anomalies_count_range | — | — | — | derived | identity | — | автоматически |
| object_anomalies_count_range.2 | П-18 | E | object_anomalies_count_range | — | — | — | manual | — | — | не сопоставлено |
| object_anomalies_count_range.3 | П-22 | E | object_anomalies_count_range | — | — | — | manual | — | — | не сопоставлено |
| outdoor_equipment_count_range | П-15 | C | outdoor_equipment_count_range | — | — | — | derived | identity | — | автоматически |
| packet_loss_range | П-63 | E | packet_loss_range | — | — | — | derived | identity | — | автоматически |
| packet_loss_range.2 | П-40 | M | packet_loss_range | — | — | — | manual | — | — | не сопоставлено |
| packet_loss_range.3 | П-53 | E | packet_loss_range | — | — | — | manual | — | — | не сопоставлено |
| pipeline_channels_count_range | П-12 | C | pipeline_channels_count_range | — | — | — | derived | identity | — | автоматически |
| precipitation_rate_range | П-60 | E | precipitation_rate_range | — | — | — | derived | identity | — | автоматически |
| precipitation_rate_range.2 | П-57 | E | precipitation_rate_range | — | — | — | manual | — | — | не сопоставлено |
| q_max | П-66 | M | Q_max | — | — | — | derived | identity | — | автоматически |
| report_template_id | П-30 | M | report_template_id | — | — | — | derived | identity | — | автоматически |
| service_zone_margin_range | П-16 | C | service_zone_margin_range | — | — | — | derived | identity | — | автоматически |
| sim_end_utc | П-04 | E | sim_end_utc | — | — | — | derived | identity | — | автоматически |
| sim_start_utc | П-24 | E | sim_start_utc | — | — | — | derived | identity | — | автоматически |
| sim_start_utc.2 | П-04 | E | sim_start_utc | — | — | — | manual | — | — | не сопоставлено |
| sim_time_scale | П-26 | E | sim_time_scale | — | — | — | derived | identity | — | автоматически |
| sim_time_scale.2 | П-04 | E | sim_time_scale | — | — | — | manual | — | — | не сопоставлено |
| sun_moon_model | П-59 | E | sun_moon_model | — | — | — | derived | identity | — | автоматически |
| swarm_size | П-69 | E | swarm_size | — | — | — | derived | identity | — | автоматически |
| swarm_size.2 | П-26 | E | swarm_size | — | — | — | manual | — | — | не сопоставлено |
| swarm_size.3 | П-49 | E | swarm_size | — | — | — | manual | — | — | не сопоставлено |
| t_max | П-66 | M | T_max | — | — | — | derived | identity | — | автоматически |
| tc_cmp_01 | П-51 | E | TC-CMP-01 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_02 | П-51 | E | TC-CMP-02 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_03 | П-51 | E | TC-CMP-03 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_04 | П-51 | E | TC-CMP-04 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_05 | П-51 | E | TC-CMP-05 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_06 | П-51 | E | TC-CMP-06 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_07 | П-51 | E | TC-CMP-07 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_08 | П-51 | E | TC-CMP-08 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_09 | П-51 | E | TC-CMP-09 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_01 | П-50 | E | TC-DYN-01 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_02 | П-50 | E | TC-DYN-02 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_03 | П-50 | E | TC-DYN-03 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_04 | П-50 | E | TC-DYN-04 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_05 | П-50 | E | TC-DYN-05 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_06 | П-50 | E | TC-DYN-06 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_07 | П-50 | E | TC-DYN-07 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_08 | П-50 | E | TC-DYN-08 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_09 | П-50 | E | TC-DYN-09 | — | — | — | derived | identity | — | автоматически |
| tc_ene_01 | П-52 | E | TC-ENE-01 | — | — | — | derived | identity | — | автоматически |
| tc_ene_02 | П-52 | E | TC-ENE-02 | — | — | — | derived | identity | — | автоматически |
| tc_ene_03 | П-52 | E | TC-ENE-03 | — | — | — | derived | identity | — | автоматически |
| tc_ene_04 | П-52 | E | TC-ENE-04 | — | — | — | derived | identity | — | автоматически |
| tc_ene_05 | П-52 | E | TC-ENE-05 | — | — | — | derived | identity | — | автоматически |
| tc_sen_01 | П-51 | E | TC-SEN-01 | — | — | — | derived | identity | — | автоматически |
| tc_sen_01.2 | П-28 | E | TC-SEN-01 | — | — | — | manual | — | — | не сопоставлено |
| tc_sen_01.3 | П-29 | E | TC-SEN-01 | — | — | — | manual | — | — | не сопоставлено |
| tc_sen_02 | П-51 | E | TC-SEN-02 | — | — | — | derived | identity | — | автоматически |
| tc_sen_02.2 | П-28 | E | TC-SEN-02 | — | — | — | manual | — | — | не сопоставлено |
| tc_sen_03 | П-51 | E | TC-SEN-03 | — | — | — | derived | identity | — | автоматически |
| tc_sen_03.2 | П-28 | E | TC-SEN-03 | — | — | — | manual | — | — | не сопоставлено |
| tc_sen_03.3 | П-29 | E | TC-SEN-03 | — | — | — | manual | — | — | не сопоставлено |
| tc_sen_04 | П-51 | E | TC-SEN-04 | — | — | — | derived | identity | — | автоматически |
| tc_sen_05 | П-51 | E | TC-SEN-05 | — | — | — | derived | identity | — | автоматически |
| tc_sen_06 | П-51 | E | TC-SEN-06 | — | — | — | derived | identity | — | автоматически |
| tc_sen_07 | П-51 | E | TC-SEN-07 | — | — | — | derived | identity | — | автоматически |
| technogenic_disasters_count_range | П-61 | E | technogenic_disasters_count_range | — | — | — | derived | identity | — | автоматически |
| technogenic_intensity_vector | П-61 | E | technogenic_intensity_vector | — | — | — | derived | identity | — | автоматически |
| technogenic_intensity_vector.2 | П-18 | E | technogenic_intensity_vector | — | — | — | manual | — | — | не сопоставлено |
| technogenic_intensity_vector.3 | П-21 | E | technogenic_intensity_vector | — | — | — | manual | — | — | не сопоставлено |
| technogenic_intensity_vector.4 | П-32 | E | technogenic_intensity_vector | — | — | — | manual | — | — | не сопоставлено |
| temperature_range | П-62 | E | temperature_range | — | — | — | derived | identity | — | автоматически |
| temperature_range.2 | П-57 | E | temperature_range | — | — | — | manual | — | — | не сопоставлено |
| terrain_elevation_range | П-62 | E | terrain_elevation_range | — | — | — | derived | identity | — | автоматически |
| terrain_elevation_range.2 | П-08 | C | terrain_elevation_range | — | — | — | manual | — | — | не сопоставлено |
| terrain_material_weights | П-11 | C | terrain_material_weights | — | — | — | derived | identity | — | автоматически |
| terrain_seed | П-08 | C | terrain_seed | — | — | — | derived | identity | — | автоматически |
| tree_density_range | П-13 | C | tree_density_range | — | — | — | derived | identity | — | автоматически |
| tree_height_range | П-62 | E | tree_height_range | — | — | — | derived | identity | — | автоматически |
| tree_height_range.2 | П-13 | C | tree_height_range | — | — | — | manual | — | — | не сопоставлено |
| tree_pipeline_intersection_cases | П-13 | C | tree_pipeline_intersection_cases | — | — | — | derived | identity | — | автоматически |
| u_min | П-66 | M | u_min | — | — | — | derived | identity | — | автоматически |
| water_bodies_count | П-09 | C | water_bodies_count | — | — | — | derived | identity | — | автоматически |
| water_body_shape_complexity | П-09 | C | water_body_shape_complexity | — | — | — | derived | identity | — | автоматически |
| wind_gust_model | П-58 | E | wind_gust_model | — | — | — | derived | identity | — | автоматически |
| wind_speed_range | П-58 | E | wind_speed_range | — | — | — | derived | identity | — | автоматически |
| z_max | П-37 | M | z_max | — | — | — | derived | identity | — | автоматически |
| zone_partition_count | П-10 | C | zone_partition_count | — | — | — | derived | identity | — | автоматически |
| zone_partition_count.2 | П-07 | C | zone_partition_count | — | — | — | manual | — | — | не сопоставлено |
| zone_rectangularness_range | П-11 | C | zone_rectangularness_range | — | — | — | derived | identity | — | автоматически |
| zone_rectangularness_range.2 | П-07 | C | zone_rectangularness_range | — | — | — | manual | — | — | не сопоставлено |
| new.key | — | — | — | — | — | — | manual | — | — | не сопоставлено |

### Сводка

- всего ключей: 123
- сопоставлено: 92
- не сопоставлено: 31
- ручных: 31
- ошибок: 0

## Территория T-03

| Поле | Значение |
| --- | --- |
| source_profile_hash | sha256:ed4f7d3c8a941db5588c16b15b3e76e0cb929ce42c63d89db2f2d4ff850806c3 |
| хэш определения | sha256:830ec2f28bef02c494f547e4a5d7ad0669fbab574184e1f70edb5fc905e62a64 |
| ключей | 123 |

### Ключи

| Ключ | Параметр | Класс | Проекция | Элемент мира | Категория | Ассет | Правило | Преобразование | Динамика | Примечание |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| anomaly_injection_profile | П-39 | E | anomaly_injection_profile | — | — | — | derived | identity | — | автоматически |
| asset_library_root | П-19 | C | asset_library_root | — | — | — | derived | identity | — | автоматически |
| asset_library_root.2 | П-15 | C | asset_library_root | — | — | — | manual | — | — | не сопоставлено |
| backend_coordination_mode | П-27 | M | backend_coordination_mode | — | — | — | derived | identity | — | автоматически |
| base_station_count | П-49 | E | base_station_count | — | — | — | derived | identity | — | автоматически |
| building_floors_range | П-14 | C | building_floors_range | — | — | — | derived | identity | — | автоматически |
| building_footprint_rectangularness | П-14 | C | building_footprint_rectangularness | — | — | — | derived | identity | — | автоматически |
| buildings_per_zone_range | П-14 | C | buildings_per_zone_range | — | — | — | derived | identity | — | автоматически |
| cable_channels_count_range | П-12 | C | cable_channels_count_range | — | — | — | derived | identity | — | автоматически |
| charging_station_count | П-54 | C | charging_station_count | — | — | — | derived | identity | — | автоматически |
| cloudiness_range | П-60 | E | cloudiness_range | — | — | — | derived | identity | — | автоматически |
| comm_link_profile | П-53 | E | comm_link_profile | — | — | — | derived | identity | — | автоматически |
| comm_shadow_zones | П-55 | C | comm_shadow_zones | — | — | — | derived | identity | — | автоматически |
| comm_windows | П-72 | M | comm_windows | — | — | — | derived | identity | — | автоматически |
| constraints_geofence | П-37 | M | constraints_geofence | — | — | — | derived | identity | — | автоматически |
| corporate_integration_enabled | П-05 | M | corporate_integration_enabled | — | — | — | derived | identity | — | автоматически |
| custom_assets_enabled | П-46 | M | custom_assets_enabled | — | — | — | derived | identity | — | автоматически |
| custom_assets_enabled.2 | П-19 | C | custom_assets_enabled | — | — | — | manual | — | — | не сопоставлено |
| custom_assets_enabled.3 | П-25 | C | custom_assets_enabled | — | — | — | manual | — | — | не сопоставлено |
| custom_assets_enabled.4 | П-41 | C | custom_assets_enabled | — | — | — | manual | — | — | не сопоставлено |
| drone_model_type | П-49 | E | drone_model_type | — | — | — | derived | identity | — | автоматически |
| edo_endpoint | П-43 | M | edo_endpoint | — | — | — | derived | identity | — | автоматически |
| equipment_class_weights | П-20 | C | equipment_class_weights | — | — | — | derived | identity | — | автоматически |
| equipment_class_weights.2 | П-03 | E | equipment_class_weights | — | — | — | manual | — | — | не сопоставлено |
| equipment_class_weights.3 | П-10 | C | equipment_class_weights | — | — | — | manual | — | — | не сопоставлено |
| equipment_height_range | П-16 | C | equipment_height_range | — | — | — | derived | identity | — | автоматически |
| fixed_step_size | П-22 | E | fixed_step_size | — | — | — | derived | identity | — | автоматически |
| geo_polygon_points | П-06 | C | geo_polygon_points | — | — | — | derived | identity | — | автоматически |
| humidity_range | П-57 | E | humidity_range | — | — | — | derived | identity | — | автоматически |
| indoor_equipment_count_range | П-15 | C | indoor_equipment_count_range | — | — | — | derived | identity | — | автоматически |
| industrial_protocol | П-44 | M | industrial_protocol | — | — | — | derived | identity | — | автоматически |
| jitter_range_ms | П-63 | E | jitter_range_ms | — | — | — | derived | identity | — | автоматически |
| jitter_range_ms.2 | П-53 | E | jitter_range_ms | — | — | — | manual | — | — | не сопоставлено |
| latency_range_ms | П-53 | E | latency_range_ms | — | — | — | derived | identity | — | автоматически |
| latitude | П-59 | E | latitude | — | — | — | derived | identity | — | автоматически |
| longitude | П-59 | E | longitude | — | — | — | derived | identity | — | автоматически |
| magistral_density_range | П-12 | C | magistral_density_range | — | — | — | derived | identity | — | автоматически |
| magistral_density_range.2 | П-03 | E | magistral_density_range | — | — | — | manual | — | — | не сопоставлено |
| mission_approval_mode | П-27 | M | mission_approval_mode | — | — | — | derived | identity | — | автоматически |
| object_anomalies_count_range | П-23 | E | object_anomalies_count_range | — | — | — | derived | identity | — | автоматически |
| object_anomalies_count_range.2 | П-18 | E | object_anomalies_count_range | — | — | — | manual | — | — | не сопоставлено |
| object_anomalies_count_range.3 | П-22 | E | object_anomalies_count_range | — | — | — | manual | — | — | не сопоставлено |
| outdoor_equipment_count_range | П-15 | C | outdoor_equipment_count_range | — | — | — | derived | identity | — | автоматически |
| packet_loss_range | П-63 | E | packet_loss_range | — | — | — | derived | identity | — | автоматически |
| packet_loss_range.2 | П-40 | M | packet_loss_range | — | — | — | manual | — | — | не сопоставлено |
| packet_loss_range.3 | П-53 | E | packet_loss_range | — | — | — | manual | — | — | не сопоставлено |
| pipeline_channels_count_range | П-12 | C | pipeline_channels_count_range | — | — | — | derived | identity | — | автоматически |
| precipitation_rate_range | П-60 | E | precipitation_rate_range | — | — | — | derived | identity | — | автоматически |
| precipitation_rate_range.2 | П-57 | E | precipitation_rate_range | — | — | — | manual | — | — | не сопоставлено |
| q_max | П-66 | M | Q_max | — | — | — | derived | identity | — | автоматически |
| report_template_id | П-30 | M | report_template_id | — | — | — | derived | identity | — | автоматически |
| service_zone_margin_range | П-16 | C | service_zone_margin_range | — | — | — | derived | identity | — | автоматически |
| sim_end_utc | П-04 | E | sim_end_utc | — | — | — | derived | identity | — | автоматически |
| sim_start_utc | П-24 | E | sim_start_utc | — | — | — | derived | identity | — | автоматически |
| sim_start_utc.2 | П-04 | E | sim_start_utc | — | — | — | manual | — | — | не сопоставлено |
| sim_time_scale | П-26 | E | sim_time_scale | — | — | — | derived | identity | — | автоматически |
| sim_time_scale.2 | П-04 | E | sim_time_scale | — | — | — | manual | — | — | не сопоставлено |
| sun_moon_model | П-59 | E | sun_moon_model | — | — | — | derived | identity | — | автоматически |
| swarm_size | П-69 | E | swarm_size | — | — | — | derived | identity | — | автоматически |
| swarm_size.2 | П-26 | E | swarm_size | — | — | — | manual | — | — | не сопоставлено |
| swarm_size.3 | П-49 | E | swarm_size | — | — | — | manual | — | — | не сопоставлено |
| t_max | П-66 | M | T_max | — | — | — | derived | identity | — | автоматически |
| tc_cmp_01 | П-51 | E | TC-CMP-01 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_02 | П-51 | E | TC-CMP-02 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_03 | П-51 | E | TC-CMP-03 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_04 | П-51 | E | TC-CMP-04 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_05 | П-51 | E | TC-CMP-05 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_06 | П-51 | E | TC-CMP-06 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_07 | П-51 | E | TC-CMP-07 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_08 | П-51 | E | TC-CMP-08 | — | — | — | derived | identity | — | автоматически |
| tc_cmp_09 | П-51 | E | TC-CMP-09 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_01 | П-50 | E | TC-DYN-01 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_02 | П-50 | E | TC-DYN-02 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_03 | П-50 | E | TC-DYN-03 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_04 | П-50 | E | TC-DYN-04 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_05 | П-50 | E | TC-DYN-05 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_06 | П-50 | E | TC-DYN-06 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_07 | П-50 | E | TC-DYN-07 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_08 | П-50 | E | TC-DYN-08 | — | — | — | derived | identity | — | автоматически |
| tc_dyn_09 | П-50 | E | TC-DYN-09 | — | — | — | derived | identity | — | автоматически |
| tc_ene_01 | П-52 | E | TC-ENE-01 | — | — | — | derived | identity | — | автоматически |
| tc_ene_02 | П-52 | E | TC-ENE-02 | — | — | — | derived | identity | — | автоматически |
| tc_ene_03 | П-52 | E | TC-ENE-03 | — | — | — | derived | identity | — | автоматически |
| tc_ene_04 | П-52 | E | TC-ENE-04 | — | — | — | derived | identity | — | автоматически |
| tc_ene_05 | П-52 | E | TC-ENE-05 | — | — | — | derived | identity | — | автоматически |
| tc_sen_01 | П-51 | E | TC-SEN-01 | — | — | — | derived | identity | — | автоматически |
| tc_sen_01.2 | П-28 | E | TC-SEN-01 | — | — | — | manual | — | — | не сопоставлено |
| tc_sen_01.3 | П-29 | E | TC-SEN-01 | — | — | — | manual | — | — | не сопоставлено |
| tc_sen_02 | П-51 | E | TC-SEN-02 | — | — | — | derived | identity | — | автоматически |
| tc_sen_02.2 | П-28 | E | TC-SEN-02 | — | — | — | manual | — | — | не сопоставлено |
| tc_sen_03 | П-51 | E | TC-SEN-03 | — | — | — | derived | identity | — | автоматически |
| tc_sen_03.2 | П-28 | E | TC-SEN-03 | — | — | — | manual | — | — | не сопоставлено |
| tc_sen_03.3 | П-29 | E | TC-SEN-03 | — | — | — | manual | — | — | не сопоставлено |
| tc_sen_04 | П-51 | E | TC-SEN-04 | — | — | — | derived | identity | — | автоматически |
| tc_sen_05 | П-51 | E | TC-SEN-05 | — | — | — | derived | identity | — | автоматически |
| tc_sen_06 | П-51 | E | TC-SEN-06 | — | — | — | derived | identity | — | автоматически |
| tc_sen_07 | П-51 | E | TC-SEN-07 | — | — | — | derived | identity | — | автоматически |
| technogenic_disasters_count_range | П-61 | E | technogenic_disasters_count_range | — | — | — | derived | identity | — | автоматически |
| technogenic_intensity_vector | П-61 | E | technogenic_intensity_vector | — | — | — | derived | identity | — | автоматически |
| technogenic_intensity_vector.2 | П-18 | E | technogenic_intensity_vector | — | — | — | manual | — | — | не сопоставлено |
| technogenic_intensity_vector.3 | П-21 | E | technogenic_intensity_vector | — | — | — | manual | — | — | не сопоставлено |
| technogenic_intensity_vector.4 | П-32 | E | technogenic_intensity_vector | — | — | — | manual | — | — | не сопоставлено |
| temperature_range | П-62 | E | temperature_range | — | — | — | derived | identity | — | автоматически |
| temperature_range.2 | П-57 | E | temperature_range | — | — | — | manual | — | — | не сопоставлено |
| terrain_elevation_range | П-62 | E | terrain_elevation_range | — | — | — | derived | identity | — | автоматически |
| terrain_elevation_range.2 | П-08 | C | terrain_elevation_range | — | — | — | manual | — | — | не сопоставлено |
| terrain_material_weights | П-11 | C | terrain_material_weights | — | — | — | derived | identity | — | автоматически |
| terrain_seed | П-08 | C | terrain_seed | — | — | — | derived | identity | — | автоматически |
| tree_density_range | П-13 | C | tree_density_range | — | — | — | derived | identity | — | автоматически |
| tree_height_range | П-62 | E | tree_height_range | — | — | — | derived | identity | — | автоматически |
| tree_height_range.2 | П-13 | C | tree_height_range | — | — | — | manual | — | — | не сопоставлено |
| tree_pipeline_intersection_cases | П-13 | C | tree_pipeline_intersection_cases | — | — | — | derived | identity | — | автоматически |
| u_min | П-66 | M | u_min | — | — | — | derived | identity | — | автоматически |
| water_bodies_count | П-09 | C | water_bodies_count | — | — | — | derived | identity | — | автоматически |
| water_body_shape_complexity | П-09 | C | water_body_shape_complexity | — | — | — | derived | identity | — | автоматически |
| wind_gust_model | П-58 | E | wind_gust_model | — | — | — | derived | identity | — | автоматически |
| wind_speed_range | П-58 | E | wind_speed_range | — | — | — | derived | identity | — | автоматически |
| z_max | П-37 | M | z_max | — | — | — | derived | identity | — | автоматически |
| zone_partition_count | П-10 | C | zone_partition_count | — | — | — | derived | identity | — | автоматически |
| zone_partition_count.2 | П-07 | C | zone_partition_count | — | — | — | manual | — | — | не сопоставлено |
| zone_rectangularness_range | П-11 | C | zone_rectangularness_range | — | — | — | derived | identity | — | автоматически |
| zone_rectangularness_range.2 | П-07 | C | zone_rectangularness_range | — | — | — | manual | — | — | не сопоставлено |
| new.key | — | — | — | — | — | — | manual | — | — | не сопоставлено |

### Сводка

- всего ключей: 123
- сопоставлено: 92
- не сопоставлено: 31
- ручных: 31
- ошибок: 0

## Сводка по модели

- территорий: 3
- всего ключей: 255
- сопоставлено: 193
- не сопоставлено: 62
- ручных: 62
- ошибок: 0
