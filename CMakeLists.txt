cmake_minimum_required(VERSION 3.20)
project(pcl_eval_native LANGUAGES CXX)

include(CTest)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(Eigen3 CONFIG REQUIRED)
find_package(PCL CONFIG REQUIRED COMPONENTS common io search kdtree features)
find_package(nlohmann_json CONFIG REQUIRED)

add_library(primitive_core
    src/primitive_pipeline.cpp
)
target_include_directories(primitive_core PUBLIC include ${PCL_INCLUDE_DIRS})
target_link_libraries(primitive_core
    PUBLIC Eigen3::Eigen ${PCL_LIBRARIES} nlohmann_json::nlohmann_json
)
target_compile_definitions(primitive_core PUBLIC ${PCL_DEFINITIONS})
if(MSVC)
    target_compile_options(primitive_core PRIVATE /W4 /permissive- /EHsc /bigobj)
else()
    target_compile_options(primitive_core PRIVATE -Wall -Wextra -Wpedantic)
endif()

add_executable(native_primitive_fit src/main.cpp)
target_link_libraries(native_primitive_fit PRIVATE primitive_core)

# Separate driver for the root-cause prior ablation; leaves the frozen runner's
# executable untouched while independent experiments are in progress.
add_executable(native_surface_competition_probe src/surface_competition_probe.cpp)
target_link_libraries(native_surface_competition_probe PRIVATE primitive_core)

# Versioned second phase: independent binary, so phase-one fits stay frozen.
add_library(primitive_core_safe src/primitive_pipeline.cpp)
target_include_directories(primitive_core_safe PUBLIC include ${PCL_INCLUDE_DIRS})
target_link_libraries(primitive_core_safe PUBLIC Eigen3::Eigen ${PCL_LIBRARIES} nlohmann_json::nlohmann_json PRIVATE robust_candidates)
target_compile_definitions(primitive_core_safe PUBLIC ${PCL_DEFINITIONS})
if(MSVC)
    target_compile_options(primitive_core_safe PRIVATE /W4 /permissive- /EHsc /bigobj)
else()
    target_compile_options(primitive_core_safe PRIVATE -Wall -Wextra -Wpedantic)
endif()
add_executable(native_surface_refine_safe src/main.cpp)
target_link_libraries(native_surface_refine_safe PRIVATE primitive_core_safe)

# Final profile and storage-only verification keep both earlier binaries intact.
add_library(primitive_core_v4 src/primitive_pipeline.cpp)
target_include_directories(primitive_core_v4 PUBLIC include ${PCL_INCLUDE_DIRS})
target_link_libraries(primitive_core_v4 PUBLIC Eigen3::Eigen ${PCL_LIBRARIES} nlohmann_json::nlohmann_json PRIVATE robust_candidates)
target_compile_definitions(primitive_core_v4 PUBLIC ${PCL_DEFINITIONS})
if(MSVC)
    target_compile_options(primitive_core_v4 PRIVATE /W4 /permissive- /EHsc /bigobj)
else()
    target_compile_options(primitive_core_v4 PRIVATE -Wall -Wextra -Wpedantic)
endif()
add_executable(native_surface_refine_v4 src/main.cpp)
target_link_libraries(native_surface_refine_v4 PRIVATE primitive_core_v4)

# Frozen v4 executable remains untouched during v5 ablations.
add_library(primitive_core_v5 src/primitive_pipeline.cpp)
target_include_directories(primitive_core_v5 PUBLIC include ${PCL_INCLUDE_DIRS})
target_link_libraries(primitive_core_v5 PUBLIC Eigen3::Eigen ${PCL_LIBRARIES} nlohmann_json::nlohmann_json PRIVATE robust_candidates)
target_compile_definitions(primitive_core_v5 PUBLIC ${PCL_DEFINITIONS})
if(MSVC)
    target_compile_options(primitive_core_v5 PRIVATE /W4 /permissive- /EHsc /bigobj)
endif()
add_executable(native_surface_refine_v5 src/main.cpp)
target_link_libraries(native_surface_refine_v5 PRIVATE primitive_core_v5)

option(PCL_EVAL_WITH_CGAL "Build independent CGAL Efficient RANSAC comparison" OFF)
if(PCL_EVAL_WITH_CGAL)
    find_package(CGAL CONFIG REQUIRED)
    add_executable(cgal_primitive_fit src/cgal_main.cpp)
    target_include_directories(cgal_primitive_fit BEFORE PRIVATE third_party/cgal_compat)
    target_link_libraries(cgal_primitive_fit PRIVATE primitive_core CGAL::CGAL)
    if(MSVC)
        target_compile_options(cgal_primitive_fit PRIVATE /bigobj /permissive- /EHsc)
    endif()
endif()

# Independent feature laboratory. It deliberately does not link primitive_core
# so experiments cannot silently change the production detector.
add_library(geometric_features src/geometric_features.cpp)
target_include_directories(geometric_features PUBLIC include PRIVATE third_party)
target_link_libraries(geometric_features PUBLIC Eigen3::Eigen)
if(MSVC)
    target_compile_options(geometric_features PRIVATE /W4 /permissive- /EHsc)
else()
    target_compile_options(geometric_features PRIVATE -Wall -Wextra -Wpedantic)
endif()

add_library(robust_candidates src/robust_candidates.cpp)
target_include_directories(robust_candidates PUBLIC include)
target_link_libraries(robust_candidates PUBLIC geometric_features Eigen3::Eigen)
if(MSVC)
    target_compile_options(robust_candidates PRIVATE /W4 /permissive- /EHsc)
else()
    target_compile_options(robust_candidates PRIVATE -Wall -Wextra -Wpedantic)
endif()
target_link_libraries(primitive_core PRIVATE robust_candidates)

add_library(cylinder_voting src/cylinder_voting.cpp)
target_include_directories(cylinder_voting PUBLIC include)
target_link_libraries(cylinder_voting PUBLIC Eigen3::Eigen)
if(MSVC)
    target_compile_options(cylinder_voting PRIVATE /W4 /permissive- /EHsc)
else()
    target_compile_options(cylinder_voting PRIVATE -Wall -Wextra -Wpedantic)
endif()

add_executable(geometry_feature_probe src/feature_probe.cpp)
target_include_directories(geometry_feature_probe PRIVATE ${PCL_INCLUDE_DIRS})
target_link_libraries(geometry_feature_probe PRIVATE
    geometric_features robust_candidates ${PCL_LIBRARIES} nlohmann_json::nlohmann_json)
target_compile_definitions(geometry_feature_probe PRIVATE ${PCL_DEFINITIONS})

add_executable(geometry_feature_synthetic src/feature_synthetic.cpp)
target_link_libraries(geometry_feature_synthetic PRIVATE geometric_features)

add_executable(geometry_boundary_synthetic src/feature_boundary_synthetic.cpp)
target_link_libraries(geometry_boundary_synthetic PRIVATE geometric_features)

add_executable(robust_candidate_synthetic src/candidate_synthetic.cpp)
target_link_libraries(robust_candidate_synthetic PRIVATE robust_candidates)

add_executable(cylinder_voting_scene_probe src/cylinder_voting_probe.cpp)
target_link_libraries(cylinder_voting_scene_probe PRIVATE
    cylinder_voting nlohmann_json::nlohmann_json)

if(BUILD_TESTING)
    add_executable(surface_v5_tests tests/test_surface_v5.cpp)
    target_include_directories(surface_v5_tests PRIVATE include ${PCL_INCLUDE_DIRS})
    target_link_libraries(surface_v5_tests PRIVATE robust_candidates Eigen3::Eigen ${PCL_LIBRARIES} nlohmann_json::nlohmann_json)
    target_compile_definitions(surface_v5_tests PRIVATE ${PCL_DEFINITIONS})
    if(MSVC)
        target_compile_options(surface_v5_tests PRIVATE /bigobj /permissive- /EHsc)
    endif()
    add_test(NAME surface_v5_tests COMMAND surface_v5_tests)
    # Include the implementation in a separate test TU to exercise private
    # support/graph invariants without exposing detector internals as public API.
    add_executable(surface_invariant_tests tests/test_surface_invariants.cpp)
    target_include_directories(surface_invariant_tests PRIVATE include ${PCL_INCLUDE_DIRS})
    target_link_libraries(surface_invariant_tests PRIVATE robust_candidates Eigen3::Eigen ${PCL_LIBRARIES} nlohmann_json::nlohmann_json)
    target_compile_definitions(surface_invariant_tests PRIVATE ${PCL_DEFINITIONS})
    if(MSVC)
        target_compile_options(surface_invariant_tests PRIVATE /bigobj /permissive- /EHsc)
    endif()
    add_test(NAME surface_invariant_tests COMMAND surface_invariant_tests)
    add_executable(primitive_core_tests tests/test_core.cpp)
    target_link_libraries(primitive_core_tests PRIVATE primitive_core)
    add_test(NAME primitive_core_tests COMMAND primitive_core_tests)
    add_executable(geometric_features_tests tests/test_geometric_features.cpp)
    target_link_libraries(geometric_features_tests PRIVATE geometric_features)
    add_test(NAME geometric_features_tests COMMAND geometric_features_tests)
    add_executable(robust_candidates_tests tests/test_robust_candidates.cpp)
    target_link_libraries(robust_candidates_tests PRIVATE robust_candidates)
    add_test(NAME robust_candidates_tests COMMAND robust_candidates_tests)
    add_executable(cylinder_voting_tests tests/test_cylinder_voting.cpp)
    target_link_libraries(cylinder_voting_tests PRIVATE cylinder_voting)
    add_test(NAME cylinder_voting_tests COMMAND cylinder_voting_tests)
endif()

