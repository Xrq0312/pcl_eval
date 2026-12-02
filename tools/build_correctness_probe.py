"""Configure test-only probes against exact source trees, without production edits."""
import json,subprocess
from pathlib import Path
BASE=Path('results/correctness_regression')
def main():
    for version in ['before','after']:
        root=BASE/version/'source';test=BASE/version/'probe';test.mkdir(exist_ok=True)
        cmake=f'''cmake_minimum_required(VERSION 3.20)
project(correctness_probe LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(BUILD_TESTING OFF CACHE BOOL "" FORCE)
add_subdirectory("{root.resolve().as_posix()}" native EXCLUDE_FROM_ALL)
add_executable(generation_probe "{Path('tools/probe_correctness_generation.cpp').resolve().as_posix()}")
target_include_directories(generation_probe PRIVATE "{(root/'include').resolve().as_posix()}")
target_link_libraries(generation_probe PRIVATE primitive_core)
target_compile_definitions(generation_probe PRIVATE PIPELINE_SOURCE="{(root/'src/primitive_pipeline.cpp').resolve().as_posix()}")
target_compile_options(generation_probe PRIVATE /bigobj /permissive- /EHsc)
'''
        if version=='after':cmake+='target_compile_definitions(generation_probe PRIVATE FIXED_COMMIT)\n'
        (test/'CMakeLists.txt').write_text(cmake)
        with (test/'build.log').open('w') as log:
            subprocess.run(['cmake','-S',str(test),'-B',str(test/'build'),'-G','Visual Studio 17 2022','-A','x64','-DCMAKE_TOOLCHAIN_FILE=C:/vcpkg/vcpkg/scripts/buildsystems/vcpkg.cmake'],stdout=log,stderr=subprocess.STDOUT,check=True)
            subprocess.run(['cmake','--build',str(test/'build'),'--config','Release','--target','generation_probe','-j','2'],stdout=log,stderr=subprocess.STDOUT,check=True)
        with (test/'result.json').open('w') as out:subprocess.run([str(test/'build/Release/generation_probe.exe')],stdout=out,check=True)
        rows=json.loads((test/'result.json').read_text());print(version,[(r['valid_normals'],r['sampled_planes'],r['three_point_sampled_planes'],r['normal_rng_equal_seeds']) for r in rows],flush=True)
if __name__=='__main__':main()
