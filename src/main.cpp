#include "pcl_eval/primitive_pipeline.hpp"
#include "pcl_eval/cloud_io.hpp"

#include <nlohmann/json.hpp>
#include <pcl/io/pcd_io.h>
#include <pcl/io/ply_io.h>
#include <pcl/point_types.h>

#include <Eigen/Core>

#include <algorithm>
#include <cctype>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace fs = std::filesystem;
using json = nlohmann::json;

namespace {
using pcl_eval::io::load_cloud;
using pcl_eval::io::load_pixel_map;
using pcl_eval::io::write_outputs;

struct Arguments {
    fs::path input;
    fs::path pixel_map;
    fs::path output_prefix;
    pcl_eval::Config config;
};

void usage() {
    std::cout
        << "native_primitive_fit --input points.txt|cloud.pcd --output-prefix PATH\n"
        << "  [--stage global_ransac|global_local|joint_opt|boundary_aware|adaptive_local|balanced_select|local_pilot|local_quota|surface_split|surface_refine|surface_regions] [--distance VALUE]\n"
        << "  [--pixel-map pixel_map.txt]\n"
        << "  [--min-points N] [--small-min-points N] [--global-iterations N]\n"
        << "  [--local-iterations N] [--adaptive-local-anchors N]\n"
        << "  [--max-refit-rmse-factor VALUE] (0 disables the post-refit gate)\n"
        << "  [--normal-k N] [--seed N] [--threads N] [--repair-invalid-normals]\n"
        << "  [--surface-experiment NAME] (repeatable; see configs/surface_refine_v4_experiments.json)\n"
        << "  [--audit-candidates]\n";
}

template <typename T>
T parse_number(const std::string& text, const char* option) {
    std::istringstream stream(text);
    T value{};
    stream >> value;
    if (!stream || !stream.eof()) {
        throw std::runtime_error(std::string("invalid value for ") + option + ": " + text);
    }
    return value;
}

Arguments parse_args(int argc, char** argv) {
    Arguments args;
    for (int i = 1; i < argc; ++i) {
        const std::string key = argv[i];
        auto value = [&]() -> std::string {
            if (++i >= argc) throw std::runtime_error("missing value after " + key);
            return argv[i];
        };
        if (key == "--input") args.input = value();
        else if (key == "--pixel-map") args.pixel_map = value();
        else if (key == "--output-prefix") args.output_prefix = value();
        else if (key == "--stage") args.config.stage = pcl_eval::parse_stage(value());
        else if (key == "--distance") args.config.distance_threshold = parse_number<double>(value(), "--distance");
        else if (key == "--min-points") args.config.min_points = parse_number<int>(value(), "--min-points");
        else if (key == "--small-min-points")
            args.config.small_min_points = parse_number<int>(value(), "--small-min-points");
        else if (key == "--global-iterations") args.config.global_iterations = parse_number<int>(value(), "--global-iterations");
        else if (key == "--local-iterations") args.config.local_iterations = parse_number<int>(value(), "--local-iterations");
        else if (key == "--adaptive-local-anchors")
            args.config.adaptive_local_anchors = parse_number<int>(value(), "--adaptive-local-anchors");
        else if (key == "--repair-invalid-normals") args.config.repair_invalid_normals = true;
        else if (key == "--surface-experiment") pcl_eval::enable_surface_experiment(args.config, value());
        else if (key == "--audit-candidates") args.config.audit_candidates = true;
        else if (key == "--accepted-candidates") args.config.accepted_candidates_file = value();
        else if (key == "--trace-stages") args.config.stage_trace_prefix = "enabled";
        else if (key == "--normal-k") args.config.normal_k = parse_number<int>(value(), "--normal-k");
        else if (key == "--max-refit-rmse-factor")
            args.config.max_refit_rmse_factor = parse_number<double>(
                value(), "--max-refit-rmse-factor");
        else if (key == "--seed") args.config.seed = parse_number<std::uint64_t>(value(), "--seed");
        else if (key == "--threads") args.config.threads = parse_number<int>(value(), "--threads");
        else if (key == "--help" || key == "-h") { usage(); std::exit(0); }
        else throw std::runtime_error("unknown option: " + key);
    }
    if (args.input.empty() || args.output_prefix.empty()) {
        usage();
        throw std::runtime_error("--input and --output-prefix are required");
    }
    if(!args.config.stage_trace_prefix.empty())args.config.stage_trace_prefix=args.output_prefix.string();
    return args;
}


}  // namespace

int main(int argc, char** argv) {
    try {
        const auto arguments = parse_args(argc, argv);
        if(!arguments.output_prefix.parent_path().empty())fs::create_directories(arguments.output_prefix.parent_path());
        const auto loaded = load_cloud(arguments.input);
        pcl_eval::OrganizedGrid grid;
        const pcl_eval::OrganizedGrid* grid_ptr = nullptr;
        if (!arguments.pixel_map.empty()) {
            grid = load_pixel_map(arguments.pixel_map, loaded.points.size());
            grid_ptr = &grid;
        }
        const auto* normals = loaded.has_normals ? &loaded.normals : nullptr;
        const auto result = pcl_eval::fit_primitives(
            loaded.points, arguments.config, normals, grid_ptr);
        write_outputs(arguments.output_prefix, loaded.points, arguments.config, result);
        std::cout << "stage=" << pcl_eval::to_string(arguments.config.stage)
                  << " points=" << loaded.points.size() << " models=" << result.models.size()
                  << " distance=" << result.distance_threshold
                  << " seconds=" << result.timing.total << '\n';
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "error: " << error.what() << '\n';
        return 2;
    }
}
