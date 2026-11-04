using System.Windows;
using System.Windows.Controls;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class ReportsPage : Page
    {
        public ReportsPage()
        {
            InitializeComponent();
            Loaded += async (_, _) => await LoadAsync();
        }

        private async Task LoadAsync()
        {
            SetBusy(true);
            ErrorBanner.Visibility = Visibility.Collapsed;
            try
            {
                var report = await ReportsService.GetBookingsAsync(
                    DateFromPicker.SelectedDate is DateTime from
                        ? DateOnly.FromDateTime(from) : null,
                    DateToPicker.SelectedDate is DateTime to
                        ? DateOnly.FromDateTime(to) : null);
                ReportsGrid.ItemsSource = report;
                EmptyState.Visibility = report.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
                StatusText.Text = $"Строк отчёта: {report.Count}";
            }
            catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                {
                    ReportsGrid.ItemsSource = null;
                    EmptyState.Visibility = Visibility.Visible;
                    EmptyState.Text = "Данные не загружены.";
                    ErrorText.Text = ApiErrors.Describe(ex);
                    ErrorBanner.Visibility = Visibility.Visible;
                    StatusText.Text = "Не удалось сформировать отчёт.";
                }
            }
            finally
            {
                SetBusy(false);
            }
        }

        private void SetBusy(bool busy)
        {
            Progress.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
            RefreshButton.IsEnabled = GenerateButton.IsEnabled = !busy;
            DateFromPicker.IsEnabled = DateToPicker.IsEnabled = !busy;
        }

        private async void Refresh_Click(object sender, RoutedEventArgs e) => await LoadAsync();

        private async void Generate_Click(object sender, RoutedEventArgs e)
        {
            if (DateFromPicker.SelectedDate is DateTime from &&
                DateToPicker.SelectedDate is DateTime to && from.Date > to.Date)
            {
                ErrorText.Text = "Начало периода не может быть позже его окончания.";
                ErrorBanner.Visibility = Visibility.Visible;
                return;
            }

            await LoadAsync();
        }
    }
}
