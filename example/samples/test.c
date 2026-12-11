int f(int a, int b)
{
    int r = 0;
    if (a < b)
    {
        r = a;
    }
    else
    {
        r = b;
    }
    for (int i = 0; i < b; i += 2)
    {
        r += i * 2;
    }
    while (r > 100)
    {
        r--;
    }
    return r;
}