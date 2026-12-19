// Tricky inputs for insert_dead_code (C++). Every function must stay compilable
// after the transform. Covers: switch/case, break/continue, goto labels, late
// declarations, sibling scopes and lambdas.
#include <vector>
#include <functional>

int classify(int code, int x) {
    int r = 0;
    switch (code) {
    case 1: r = x + 1; break;
    case 2: r = x * 2; break;
    case 3:
    case 4:
    case 5: r = -x; break;
    default: r = 0;
    }
    return r;
}

int loops(const std::vector<int>& v) {
    int sum = 0;
    for (int i = 0; i < (int)v.size(); ++i) {
        if (v[i] < 0) continue;
        if (v[i] > 100) break;
        sum += v[i];
    }
    int k = 0;
    while (k < 10) {
        ++k;
        if (k == 5) continue;
        sum -= k;
    }
    return sum;
}

int with_goto(int n) {
    int acc = 0;
    for (int i = 0; i < n; ++i) {
        acc += i;
        if (acc > 50) goto done;
    }
    acc = -acc;
done:
    return acc;
}

int late_decl(int a) {
    int x = a + 1;
    if (x > 3) {
        int inner = x * 2;
        x += inner;
    }
    int y = x - 1;
    y = y * 2;
    return x + y;
}

int sibling_scopes(int a) {
    int out = 0;
    {
        int only_here = a * 3;
        out += only_here;
    }
    {
        int other = a - 1;
        out -= other;
    }
    return out;
}

int with_lambda(int base) {
    int total = base;
    auto add = [&](int v) {
        int tmp = v + 1;
        if (tmp > 10) return tmp;
        total += tmp;
        return total;
    };
    total = add(3);
    total = add(total);
    return total;
}

int switch_in_loop(const std::vector<int>& ops) {
    int acc = 0;
    for (int op : ops) {
        switch (op) {
        case 0: acc += 1; break;
        case 1: acc -= 1; continue;
        default: acc *= 2; break;
        }
        acc += 10;
    }
    return acc;
}

int with_ifdef(int n) {
    int res = 0;
#ifdef ENABLE_EXTRA
    int extra_only = n * 2;
    for (int i = 0; i < n; ++i) {
        res += extra_only + i;
    }
#else
    for (int i = 0; i < n; ++i) {
        res += i;
    }
#endif
    return res;
}

int main() {
    std::vector<int> v{1, -2, 3, 200, 5};
    return classify(2, 3) + loops(v) + with_goto(20) + late_decl(4)
         + sibling_scopes(5) + with_lambda(1) + switch_in_loop({0, 1, 2})
         + with_ifdef(4);
}
