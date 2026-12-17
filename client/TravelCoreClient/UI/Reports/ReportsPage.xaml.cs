using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using OxyPlot.Legends;
using OxyPlot;
using OxyPlot.Axes;
using OxyPlot.Series;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class ReportsPage : Page
    {
        private static readonly CultureInfo RussianCulture =
            CultureInfo.GetCultureInfo("ru-RU");
        private static bool _hasSavedPeriod;
        private static DateTime? _savedDateFrom;
        private static DateTime? _savedDateTo;
        private CancellationTokenSource? _requestCancellation;
        private int _requestVersion;
        private bool _isInitializing;
        private bool _hasInitialized;

        public ReportsPage()
        {
            InitializeComponent();
            Loaded += Page_Loaded;
            Unloaded += Page_Unloaded;
        }

        private async void Page_Loaded(object sender, RoutedEventArgs e)
        {
            if (_hasInitialized) return;
            _hasInitialized = true;

            var today = DateTime.Today;
            SetPeriod(
                _hasSavedPeriod
                    ? _savedDateFrom
                    : new DateTime(today.Year, today.Month, 1),
                _hasSavedPeriod ? _savedDateTo : today);
            await LoadAsync();
        }

        private void Page_Unloaded(object sender, RoutedEventArgs e)
        {
            _requestVersion++;
            _requestCancellation?.Cancel();
        }

        private async Task LoadAsync()
        {
            if (!ValidatePeriod()) return;

            _requestCancellation?.Cancel();
            var cancellation = new CancellationTokenSource();
            _requestCancellation = cancellation;
            var version = ++_requestVersion;
            DateOnly? dateFrom = DateFromPicker.SelectedDate is DateTime from
                ? DateOnly.FromDateTime(from)
                : null;
            DateOnly? dateTo = DateToPicker.SelectedDate is DateTime to
                ? DateOnly.FromDateTime(to)
                : null;

            SetBusy(true);
            ErrorBanner.Visibility = Visibility.Collapsed;
            try
            {
                var monthlyRequest = ReportsService.GetBookingsByMonthAsync(
                    dateFrom, dateTo, cancellation.Token);
                var countryRequest = ReportsService.GetRevenueByCountryAsync(
                    dateFrom, dateTo, cancellationToken: cancellation.Token);
                var statusRequest = ReportsService.GetBookingStatusShareAsync(
                    dateFrom, dateTo, cancellation.Token);
                await Task.WhenAll(monthlyRequest, countryRequest, statusRequest);

                if (version != _requestVersion) return;
                var monthly = await monthlyRequest;
                var countries = await countryRequest;
                var statuses = await statusRequest;
                ShowReport(monthly, countries, statuses);
            }
            catch (OperationCanceledException) when (cancellation.IsCancellationRequested)
            {
            }
            catch (Exception ex)
            {
                if (version == _requestVersion && !ApiErrors.IsUnauthorized(ex))
                    ShowError(ex);
            }
            finally
            {
                if (version == _requestVersion)
                    SetBusy(false);
                if (ReferenceEquals(_requestCancellation, cancellation))
                    _requestCancellation = null;
                cancellation.Dispose();
            }
        }

        private void ShowReport(
            IReadOnlyList<BookingMonthReportDto> monthly,
            CountryRevenueReportDto countries,
            BookingStatusReportDto statuses)
        {
            TotalBookingsText.Text = statuses.TotalBookings.ToString("N0", RussianCulture);
            RevenueText.Text = MoneyFormatter.Format(
                statuses.NetRevenue, statuses.Currency);
            AverageCheckText.Text = MoneyFormatter.Format(
                statuses.AverageCheck, statuses.Currency);
            CancelledText.Text = statuses.CancelledCount.ToString("N0", RussianCulture);

            MonthlyPlot.Model = BuildMonthlyChart(monthly);
            CountryPlot.Model = BuildCountryChart(countries);
            StatusPlot.Model = BuildStatusChart(statuses.Statuses);

            var hasBookings = statuses.TotalBookings > 0;
            EmptyState.Visibility = hasBookings ? Visibility.Collapsed : Visibility.Visible;
            StatusText.Text = hasBookings
                ? $"Бронирований: {statuses.TotalBookings}; стран в отчёте: {countries.Items.Count}"
                : "Отчёты сформированы без записей за выбранный период.";
        }

        private void ShowError(Exception ex)
        {
            ErrorText.Text = ApiErrors.Describe(ex);
            ErrorBanner.Visibility = Visibility.Visible;
            EmptyState.Text = "Не удалось загрузить данные отчёта.";
            EmptyState.Visibility = Visibility.Visible;
            TotalBookingsText.Text = RevenueText.Text =
                AverageCheckText.Text = CancelledText.Text = "—";
            MonthlyPlot.Model = CountryPlot.Model = StatusPlot.Model = null;
            StatusText.Text = "Не удалось сформировать отчёты.";
        }

        private static PlotModel BuildMonthlyChart(
            IReadOnlyList<BookingMonthReportDto> reports)
        {
            var model = CreatePlotModel();
            var monthAxis = new CategoryAxis
            {
                Position = AxisPosition.Left,
                Title = "Месяц",
                GapWidth = 0.3
            };
            foreach (var report in reports)
                monthAxis.Labels.Add(report.Month);
            model.Axes.Add(monthAxis);
            model.Axes.Add(new LinearAxis
            {
                Position = AxisPosition.Bottom,
                Title = "Бронирования",
                Minimum = 0,
                AbsoluteMinimum = 0,
                MinimumPadding = 0,
                MaximumPadding = 0.12,
                MajorStep = 1,
                StringFormat = "N0"
            });

            AddMonthlySeries(
                model, reports, "В работе", Blue,
                report => report.InProgressCount,
                report => report.InProgressPercent);
            AddMonthlySeries(
                model, reports, "Завершено", Green,
                report => report.CompletedCount,
                report => report.CompletedPercent);
            AddMonthlySeries(
                model, reports, "Отменено", Red,
                report => report.CancelledCount,
                report => report.CancelledPercent);
            AddMonthlySeries(
                model, reports, "Истекло", Gray,
                report => report.ExpiredCount,
                report => report.ExpiredPercent);
            return model;
        }

        private static void AddMonthlySeries(
            PlotModel model,
            IReadOnlyList<BookingMonthReportDto> reports,
            string title,
            string color,
            Func<BookingMonthReportDto, int> value,
            Func<BookingMonthReportDto, decimal> percent)
        {
            var series = new BarSeries
            {
                Title = title,
                IsStacked = true,
                FillColor = OxyColor.Parse(color),
                TrackerFormatString =
                    "{0}\n{1}: {2:0}\nДоля статуса за месяц: {FormattedShare}"
            };
            foreach (var report in reports)
            {
                series.Items.Add(new ReportBarItem
                {
                    Value = value(report),
                    FormattedShare = FormatShare(percent(report))
                });
            }
            model.Series.Add(series);
        }

        private static PlotModel BuildCountryChart(CountryRevenueReportDto report)
        {
            var model = CreatePlotModel();
            var countryAxis = new CategoryAxis
            {
                Position = AxisPosition.Left,
                Title = "Страна",
                GapWidth = 0.45
            };
            foreach (var country in report.Items)
                countryAxis.Labels.Add(country.CountryName);
            model.Axes.Add(countryAxis);
            model.Axes.Add(new LinearAxis
            {
                Position = AxisPosition.Bottom,
                Title = "Выручка, ₽",
                Minimum = 0,
                AbsoluteMinimum = 0,
                MinimumPadding = 0,
                MaximumPadding = 0.12,
                StringFormat = "N0"
            });

            var series = new BarSeries
            {
                Title = "Чистая выручка",
                FillColor = OxyColor.Parse(Blue),
                TrackerFormatString =
                    "{0}\n{1}\nБронирований: {BookingCount}\n" +
                    "Выручка: {FormattedRevenue}\nДоля выручки: {FormattedShare}"
            };
            foreach (var country in report.Items)
            {
                series.Items.Add(new ReportBarItem
                {
                    Value = (double)country.Revenue,
                    BookingCount = country.BookingsCount,
                    FormattedRevenue = MoneyFormatter.Format(
                        country.Revenue, country.Currency),
                    FormattedShare = FormatShare(country.RevenuePercent)
                });
            }
            model.Series.Add(series);
            return model;
        }

        private static PlotModel BuildStatusChart(
            IReadOnlyList<BookingStatusShareDto> statuses)
        {
            var model = CreatePlotModel();
            model.Legends.Clear();
            model.Legends.Add(CreateLegend(
                LegendPosition.RightMiddle, LegendOrientation.Vertical));
            var series = new PieSeries
            {
                InnerDiameter = 0.56,
                StrokeThickness = 1,
                TrackerFormatString = "{1}: {2:0} ({3:P1})"
            };
            foreach (var status in statuses.Where(item => item.BookingCount > 0))
            {
                series.Slices.Add(new PieSlice(status.Label, status.BookingCount)
                {
                    Fill = StatusColor(status)
                });
            }
            if (series.Slices.Count > 0)
                model.Series.Add(series);
            return model;
        }

        private static PlotModel CreatePlotModel()
        {
            var model = new PlotModel
            {
                Background = OxyColors.White,
                PlotAreaBackground = OxyColors.White,
                PlotAreaBorderColor = OxyColor.Parse("#DCE5F2"),
                TextColor = OxyColor.Parse("#566987"),
                DefaultFontSize = 12
            };
            model.Legends.Add(CreateLegend(
                LegendPosition.BottomCenter, LegendOrientation.Horizontal));
            return model;
        }

        private static Legend CreateLegend(
            LegendPosition position, LegendOrientation orientation) => new()
        {
            LegendPlacement = LegendPlacement.Outside,
            LegendPosition = position,
            LegendOrientation = orientation,
            LegendBorderThickness = 0
        };

        private static OxyColor StatusColor(BookingStatusShareDto status) =>
            status.Category switch
            {
                "completed" => OxyColor.Parse(Green),
                "cancelled" => OxyColor.Parse(Red),
                "expired" => OxyColor.Parse(Gray),
                _ => status.Status switch
                {
                    "draft" => OxyColor.Parse(Blue),
                    "visa_pending" => OxyColor.Parse("#5790F2"),
                    "awaiting_payment" => OxyColor.Parse("#8AB0F5"),
                    _ => OxyColor.Parse("#142B4F")
                }
            };

        private static string FormatShare(decimal percentage) =>
            $"{percentage.ToString("N1", RussianCulture)}%";

        private async void Refresh_Click(object sender, RoutedEventArgs e) =>
            await LoadAsync();

        private async void Generate_Click(object sender, RoutedEventArgs e) =>
            await LoadAsync();

        private async void QuickPeriod_Click(object sender, RoutedEventArgs e)
        {
            var today = DateTime.Today;
            DateTime? dateFrom;
            DateTime? dateTo;
            switch ((sender as Button)?.Tag as string)
            {
                case "month":
                    dateFrom = new DateTime(today.Year, today.Month, 1);
                    dateTo = today;
                    break;
                case "quarter":
                    var quarterMonth = ((today.Month - 1) / 3) * 3 + 1;
                    dateFrom = new DateTime(today.Year, quarterMonth, 1);
                    dateTo = today;
                    break;
                case "year":
                    dateFrom = new DateTime(today.Year, 1, 1);
                    dateTo = today;
                    break;
                case "all":
                    dateFrom = null;
                    dateTo = null;
                    break;
                default:
                    return;
            }
            SetPeriod(dateFrom, dateTo);
            await LoadAsync();
        }

        private bool ValidatePeriod()
        {
            var from = DateFromPicker.SelectedDate;
            var to = DateToPicker.SelectedDate;
            if (from.HasValue != to.HasValue)
            {
                ErrorText.Text =
                    "Укажите обе даты периода или очистите обе даты, чтобы выбрать весь период.";
                ErrorBanner.Visibility = Visibility.Visible;
                return false;
            }

            if (from.HasValue && to.HasValue && from.Value.Date > to.Value.Date)
            {
                ErrorText.Text = "Начало периода не может быть позже его окончания.";
                ErrorBanner.Visibility = Visibility.Visible;
                return false;
            }

            ErrorBanner.Visibility = Visibility.Collapsed;
            return true;
        }

        private void PeriodDate_SelectedDateChanged(
            object? sender,
            SelectionChangedEventArgs e)
        {
            if (_isInitializing) return;
            SavePeriod();
        }

        private void SetPeriod(DateTime? dateFrom, DateTime? dateTo)
        {
            _isInitializing = true;
            try
            {
                DateFromPicker.SelectedDate = dateFrom;
                DateToPicker.SelectedDate = dateTo;
            }
            finally
            {
                _isInitializing = false;
            }
            SavePeriod();
        }

        private void SavePeriod()
        {
            _savedDateFrom = DateFromPicker.SelectedDate;
            _savedDateTo = DateToPicker.SelectedDate;
            _hasSavedPeriod = true;
            AllTimeLabel.Visibility =
                _savedDateFrom is null && _savedDateTo is null
                    ? Visibility.Visible
                    : Visibility.Collapsed;
        }

        private void Plot_PreviewMouseWheel(
            object sender,
            System.Windows.Input.MouseWheelEventArgs e)
        {
            ReportsScrollViewer.ScrollToVerticalOffset(
                ReportsScrollViewer.VerticalOffset - e.Delta);
            e.Handled = true;
        }

        private void SetBusy(bool busy)
        {
            Progress.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
            RefreshButton.IsEnabled = !busy;
            DateFromPicker.IsEnabled = DateToPicker.IsEnabled = !busy;
        }

        private const string Blue = "#1E6BF1";
        private const string Green = "#08733C";
        private const string Red = "#B42318";
        private const string Gray = "#718096";

        private sealed class ReportBarItem : BarItem
        {
            public int BookingCount { get; set; }
            public string FormattedRevenue { get; set; } = "";
            public string FormattedShare { get; set; } = "";
        }
    }
}
