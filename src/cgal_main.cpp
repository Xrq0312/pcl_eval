#include <CGAL/Simple_cartesian.h>
#include <CGAL/Shape_detection/Efficient_RANSAC/Efficient_RANSAC_traits.h>
#include <CGAL/Shape_detection/Efficient_RANSAC.h>
#include <CGAL/property_map.h>
#include <CGAL/Random.h>
#include <CGAL/version.h>
#include "pcl_eval/cloud_io.hpp"
#include <chrono>
#include <tuple>
#define PCL_EVAL_STRINGIFY_IMPL(x) #x
#define PCL_EVAL_STRINGIFY(x) PCL_EVAL_STRINGIFY_IMPL(x)

using Kernel = CGAL::Simple_cartesian<double>;
using Entry = std::tuple<Kernel::Point_3, Kernel::Vector_3, int>;
using Input = std::vector<Entry>;
using Traits = CGAL::Shape_detection::Efficient_RANSAC_traits<Kernel, Input,
    CGAL::Nth_of_tuple_property_map<0, Entry>, CGAL::Nth_of_tuple_property_map<1, Entry>>;
using Ransac = CGAL::Shape_detection::Efficient_RANSAC<Traits>;
using Plane = CGAL::Shape_detection::Plane<Traits>;
using Sphere = CGAL::Shape_detection::Sphere<Traits>;
using Cylinder = CGAL::Shape_detection::Cylinder<Traits>;

int main(int argc, char** argv) {
    using namespace pcl_eval;
    using Clock = std::chrono::steady_clock;
    try {
        Config config;
        std::filesystem::path input_path, output_path, pixel_map;
        double cluster = 0.0, probability = 0.01;
        for (int i = 1; i < argc; ++i) {
            const std::string key(argv[i]);
            auto value = [&]() { if (++i >= argc) throw std::runtime_error("missing option value"); return std::string(argv[i]); };
            if (key == "--input") input_path = value();
            else if (key == "--output-prefix") output_path = value();
            else if (key == "--pixel-map") pixel_map = value();
            else if (key == "--distance") config.distance_threshold = std::stod(value());
            else if (key == "--cluster-distance") cluster = std::stod(value());
            else if (key == "--probability") probability = std::stod(value());
            else if (key == "--min-points") config.min_points = std::stoi(value());
            else if (key == "--seed") config.seed = std::stoull(value());
            else if (key == "--threads") config.threads = std::stoi(value());
            else if (key == "--normal-k") config.normal_k = std::stoi(value());
            else if (key == "--normal-angle") config.normal_angle_deg = std::stod(value());
            else if (key == "--repair-invalid-normals") config.repair_invalid_normals = true;
            else throw std::runtime_error("unknown option: " + key);
        }
        if (input_path.empty() || output_path.empty() || config.min_points < 3 || cluster < 0 ||
            probability <= 0 || probability >= 1 || config.normal_angle_deg <= 0 || config.normal_angle_deg >= 90)
            throw std::runtime_error("invalid CGAL arguments");
        const auto loaded = io::load_cloud(input_path);
        OrganizedGrid grid;
        if (!pixel_map.empty()) grid = io::load_pixel_map(pixel_map, loaded.points.size());
        const auto begin = Clock::now();
        auto prepared = prepare_input_normals(loaded.points, config,
            loaded.has_normals ? &loaded.normals : nullptr, pixel_map.empty() ? nullptr : &grid);
        FitResult result;
        result.normals = prepared.normals;
        result.spacing = prepared.spacing;
        result.distance_threshold = prepared.distance_threshold;
        result.timing.normals = std::chrono::duration<double>(Clock::now() - begin).count();
        Input input;
        input.reserve(loaded.points.size());
        for (std::size_t i = 0; i < loaded.points.size(); ++i) {
            const auto& p = loaded.points[i]; const auto& n = prepared.normals[i];
            if (n.allFinite() && n.norm() > 1e-12)
                input.emplace_back(Kernel::Point_3(p.x(), p.y(), p.z()), Kernel::Vector_3(n.x(), n.y(), n.z()), static_cast<int>(i));
        }
        if (input.size() < 4) throw std::runtime_error("too few valid input normals for CGAL");
        CGAL::get_default_random() = CGAL::Random(static_cast<unsigned int>(config.seed));
        Ransac ransac;
        ransac.set_input(input);
        ransac.add_shape_factory<Plane>();
        ransac.add_shape_factory<Sphere>();
        ransac.add_shape_factory<Cylinder>();
        Ransac::Parameters parameters;
        parameters.epsilon = result.distance_threshold;
        parameters.cluster_epsilon = cluster > 0 ? cluster : 4.0 * result.spacing;
        parameters.normal_threshold = std::cos(config.normal_angle_deg * 3.14159265358979323846 / 180.0);
        parameters.min_points = static_cast<std::size_t>(config.min_points);
        parameters.probability = probability;
        const auto detect_begin = Clock::now();
        ransac.detect(parameters);
        result.labels.assign(loaded.points.size(), -1);
        for (const auto& shape : ransac.shapes()) {
            PrimitiveModel model;
            if (const auto* plane = dynamic_cast<const Plane*>(shape.get())) {
                const auto n = plane->plane_normal();
                model.type = PrimitiveType::Plane;
                model.coefficients = {n.x(), n.y(), n.z(), plane->d()};
            } else if (const auto* sphere = dynamic_cast<const Sphere*>(shape.get())) {
                const auto c = sphere->center();
                model.type = PrimitiveType::Sphere;
                model.coefficients = {c.x(), c.y(), c.z(), sphere->radius()};
            } else if (const auto* cylinder = dynamic_cast<const Cylinder*>(shape.get())) {
                const auto p = cylinder->axis().point();
                const auto v = cylinder->axis().to_vector();
                const double length = std::sqrt(v.squared_length());
                model.type = PrimitiveType::Cylinder;
                model.coefficients = {p.x(), p.y(), p.z(), v.x()/length, v.y()/length, v.z()/length, cylinder->radius()};
            } else continue;
            double squared = 0;
            const int id = static_cast<int>(result.models.size());
            for (std::size_t index : shape->indices_of_assigned_points()) {
                // Efficient RANSAC reorders its input. Carry the original ID with it.
                const int original = std::get<2>(input[index]);
                if (result.labels[original] >= 0) throw std::runtime_error("CGAL duplicate ownership");
                result.labels[original] = id;
                model.points.push_back(original);
                squared += shape->squared_distance(std::get<0>(input[index]));
            }
            std::sort(model.points.begin(), model.points.end());
            model.rmse = std::sqrt(squared / std::max<std::size_t>(1, model.points.size()));
            model.fit_threshold = result.distance_threshold;
            model.proposal_source = "CGAL Efficient_RANSAC";
            result.models.push_back(std::move(model));
        }
        result.premerge_models = result.models;
        result.premerge_labels = result.labels;
        result.timing.proposals = std::chrono::duration<double>(Clock::now() - detect_begin).count();
        result.timing.total = std::chrono::duration<double>(Clock::now() - begin).count();
        io::write_outputs(output_path, loaded.points, config, result, "CGAL-" PCL_EVAL_STRINGIFY(CGAL_VERSION) "-Efficient_RANSAC",
            {{"method", "cgal_ransac"}, {"stage", "cgal_ransac"}, {"cluster_distance", parameters.cluster_epsilon},
             {"probability", probability}, {"normal_valid_points", input.size()}});
        std::cout << "CGAL models=" << result.models.size() << " seconds=" << result.timing.total << '\n';
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "CGAL error: " << error.what() << '\n';
        return 2;
    }
}
